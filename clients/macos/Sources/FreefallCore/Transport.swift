import FreefallProtocol
import Darwin
import Foundation
import os

/// A single connection carrying complete lines without delimiters.
public protocol CoreTransport: Sendable {
    /// Ordered stdout records or framing failure.
    var lines: AsyncStream<Result<Data, ProtocolError>> { get }
    /// Writes one record.
    func send(_ line: Data) async throws
    /// Closes the client's end of the connection.
    func close() async
}

/// A controllable peer for headless tests.
public actor MemoryTransport: CoreTransport {
    private nonisolated let channel = AsyncStream<Result<Data, ProtocolError>>.makeStream()
    /// Test input in arrival order.
    public nonisolated var lines: AsyncStream<Result<Data, ProtocolError>> { channel.stream }
    /// Client output in send order.
    public private(set) var sent: [Data] = []

    /// Creates an empty conversation.
    public init() {}

    /// Delivers a simulated stdout record.
    public nonisolated func receive(_ line: Data) { channel.continuation.yield(.success(line)) }
    /// Captures a command.
    public func send(_ line: Data) { sent.append(line) }
    /// Simulates end of file.
    public func close() { channel.continuation.finish() }
}

/// Child process with independent blocking readers for stdout and stderr.
public actor ProcessTransport: CoreTransport {
    /// Framed stdout, finished after the final pipe read.
    public nonisolated let lines: AsyncStream<Result<Data, ProtocolError>>
    private let process: Process
    private let writer: FileHandle
    private let continuation: AsyncStream<Result<Data, ProtocolError>>.Continuation
    private static let logger = Logger(subsystem: "app.freefall.mac", category: "core")

    /// Starts the child with the supplied environment.
    public init(_ launch: Launch, environment: [String: String]) throws {
        let child = Process()
        let input = Pipe(), output = Pipe(), errors = Pipe()
        child.executableURL = launch.executable
        child.currentDirectoryURL = launch.directory
        child.arguments = launch.arguments
        child.environment = environment
        child.standardInput = input
        child.standardOutput = output
        child.standardError = errors
        process = child
        writer = input.fileHandleForWriting
        guard fcntl(writer.fileDescriptor, F_SETNOSIGPIPE, 1) != -1 else { throw CocoaError(.fileWriteUnknown) }
        let channel = AsyncStream<Result<Data, ProtocolError>>.makeStream()
        lines = channel.stream
        continuation = channel.continuation
        try child.run()

        DispatchQueue.global().async {
            Self.read(output.fileHandleForReading, into: channel.continuation)
        }
        DispatchQueue.global().async {
            Self.log(errors.fileHandleForReading)
        }
    }

    /// Terminates each JSON record with LF.
    public func send(_ line: Data) throws {
        guard !line.contains(10) else { throw ProtocolError.invalid }
        try writer.write(contentsOf: line + [10])
    }

    /// EOF asks the core to stop even after malformed output.
    public func close() {
        continuation.finish()
        do { try writer.close() } catch { Self.logger.error("Could not close core input: \(error)") }
    }

    private static func read(_ reader: FileHandle,
                             into continuation: AsyncStream<Result<Data, ProtocolError>>.Continuation) {
        defer { continuation.finish() }
        var framer = LineFramer()
        do {
            while let chunk = try readChunk(reader) {
                for line in try framer.append(chunk) { continuation.yield(.success(line)) }
            }
        } catch let error as ProtocolError {
            continuation.yield(.failure(error))
        } catch {
            logger.error("Core output failed: \(error)")
        }
    }

    private static func log(_ reader: FileHandle) {
        do {
            while let chunk = try readChunk(reader) {
                logger.debug("\(String(decoding: chunk, as: UTF8.self), privacy: .private)")
            }
        } catch {
            logger.error("Core diagnostics failed: \(error)")
        }
    }

    // FileHandle.read(upToCount:) can wait for a full buffer while the peer waits for a reply.
    private static func readChunk(_ reader: FileHandle) throws -> Data? {
        let capacity = 16 * 1024
        var bytes = Data(count: capacity)
        while true {
            let count = bytes.withUnsafeMutableBytes { buffer in
                Darwin.read(reader.fileDescriptor, buffer.baseAddress, capacity)
            }
            if count == 0 { return nil }
            if count > 0 { return bytes.prefix(count) }
            if errno != EINTR { throw POSIXError(POSIXErrorCode(rawValue: errno) ?? .EIO) }
        }
    }
}
