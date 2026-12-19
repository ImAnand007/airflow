import Foundation

package struct ProcessCommandRunner: CommandRunning, Sendable {
    package init() {}

    package func run(_ invocation: CommandInvocation) async throws -> CommandResult {
        try Task.checkCancellation()
        let control = ProcessControl()

        return try await withTaskCancellationHandler {
            try await withCheckedThrowingContinuation { (continuation: CheckedContinuation<CommandResult, Error>) in
                let timer = TimerBox(control: control)
                let delay = max(invocation.timeoutInSeconds, 0.001)
                DispatchQueue.global(qos: .utility).asyncAfter(deadline: .now() + delay, execute: timer.item)

                DispatchQueue.global(qos: .userInitiated).async {
                    defer { timer.cancel() }
                    do {
                        let result = try Self.execute(invocation, control: control)
                        Self.resume(continuation, with: result, control: control)
                    } catch {
                        let state = control.finish()
                        continuation.resume(throwing: Self.error(for: state, original: error))
                    }
                }
            }
        } onCancel: {
            control.cancel()
        }
    }

    private static func execute(_ invocation: CommandInvocation, control: ProcessControl) throws -> CommandResult {
        guard invocation.executable.hasPrefix("/"),
              !invocation.arguments.contains(where: { $0.contains("\0") }) else {
            throw ConnectionError.commandFailed
        }

        let process = Process()
        process.executableURL = URL(fileURLWithPath: invocation.executable)
        process.arguments = invocation.arguments
        process.environment = invocation.environment
        process.standardInput = FileHandle.nullDevice
        let outputPipe = Pipe()
        let errorPipe = Pipe()
        process.standardOutput = outputPipe
        process.standardError = errorPipe

        do {
            try process.run()
        } catch {
            throw ConnectionError.commandFailed
        }

        try control.register(process)

        let output = DataBox()
        let errors = DataBox()
        let group = DispatchGroup()

        group.enter()
        DispatchQueue.global(qos: .utility).async {
            output.data = outputPipe.fileHandleForReading.readDataToEndOfFile()
            group.leave()
        }

        group.enter()
        DispatchQueue.global(qos: .utility).async {
            errors.data = errorPipe.fileHandleForReading.readDataToEndOfFile()
            group.leave()
        }

        group.wait()
        process.waitUntilExit()

        return CommandResult(
            exitCode: process.terminationStatus,
            standardOutput: output.data,
            standardError: errors.data
        )
    }

    private static func resume(
        _ continuation: CheckedContinuation<CommandResult, Error>,
        with result: CommandResult,
        control: ProcessControl
    ) {
        switch control.finish() {
        case .running:
            continuation.resume(returning: result)
        case .expired:
            continuation.resume(throwing: ConnectionError.timedOut)
        case .cancelled:
            continuation.resume(throwing: CancellationError())
        }
    }

    private static func error(for state: ProcessFinish, original: Error) -> Error {
        switch state {
        case .expired:
            ConnectionError.timedOut
        case .cancelled:
            CancellationError()
        case .running:
            (original as? ConnectionError) ?? ConnectionError.commandFailed
        }
    }
}
