import Foundation

enum ProcessFinish: Sendable {
    case running, expired, cancelled
}

final class ProcessControl: @unchecked Sendable {
    private let lock = NSLock()
    private var process: Process?
    private var isExpired = false
    private var isCancelled = false
    private var isFinished = false

    func register(_ process: Process) throws {
        lock.lock()
        if isExpired {
            lock.unlock()
            terminate(process)
            throw ConnectionError.timedOut
        }
        if isCancelled {
            lock.unlock()
            terminate(process)
            throw CancellationError()
        }
        self.process = process
        lock.unlock()
    }

    func expire() {
        lock.lock()
        guard !isFinished, !isExpired, !isCancelled else {
            lock.unlock()
            return
        }
        isExpired = true
        let running = process
        lock.unlock()
        if let running { terminate(running) }
    }

    func cancel() {
        lock.lock()
        guard !isFinished, !isExpired, !isCancelled else {
            lock.unlock()
            return
        }
        isCancelled = true
        let running = process
        lock.unlock()
        if let running { terminate(running) }
    }

    func finish() -> ProcessFinish {
        lock.lock()
        defer { lock.unlock() }
        isFinished = true
        process = nil
        if isExpired { return .expired }
        if isCancelled { return .cancelled }

        return .running
    }

    private func terminate(_ process: Process) {
        if process.isRunning { process.terminate() }
    }
}

final class DataBox: @unchecked Sendable {
    var data = Data()
}

final class TimerBox: @unchecked Sendable {
    let item: DispatchWorkItem

    init(control: ProcessControl) {
        item = DispatchWorkItem { control.expire() }
    }

    func cancel() {
        item.cancel()
    }
}
