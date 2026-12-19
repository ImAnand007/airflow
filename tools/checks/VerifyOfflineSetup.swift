import Darwin
import Foundation

@main
@MainActor
struct VerifyOfflineSetup {
    private enum Failure: Error, Sendable {
        case usage, application, infoPlist, release, marker, payloadSource
        case setup, setupIssue(SetupIssue), incomplete, requiredItems, payloadSizes, installedSizes
        case reuse, unexpected, coreVersion

        var code: String {
            switch self {
            case .usage: return "usage"
            case .application: return "application"
            case .infoPlist: return "info_plist"
            case .release: return "release"
            case .marker: return "bundled_payload_marker"
            case .payloadSource: return "payload_source"
            case .setup: return "setup"
            case .setupIssue(let issue): return "setup_\(Self.issueCode(issue))"
            case .incomplete: return "incomplete"
            case .requiredItems: return "required_items"
            case .payloadSizes: return "payload_sizes"
            case .installedSizes: return "installed_sizes"
            case .reuse: return "reuse"
            case .unexpected: return "unexpected"
            case .coreVersion: return "core_version"
            }
        }

        private static func issueCode(_ issue: SetupIssue) -> String {
            switch issue {
            case .manifest: return "manifest"
            case .offline: return "offline"
            case .network: return "network"
            case .hash: return "hash"
            case .size: return "size"
            case .unpack: return "unpack"
            case .storage: return "storage"
            case .http: return "http"
            case .space: return "space"
            }
        }
    }

    private struct FileIdentity: Equatable {
        let device: dev_t
        let inode: ino_t
        let fileType: mode_t
    }

    private struct PassSummary {
        let milliseconds: Int
        let totalBytes: Int64
    }

    private struct Metrics {
        let coldMilliseconds: Int
        let secondMilliseconds: Int
        let totalBytes: Int64
        let installedBytes: Int64
    }

    private static let requiredIdentifiers: Set<String> = [
        "runtime", "core", "models/selector", "models/prefilter", "models/stt",
    ]
    private static let directoryPermissions = 0o700
    private static let maximumVersionBytes = 1024
    private static let millisecondsPerSecond = 1_000.0
    private static let receiptName = "installed.json"

    static func main() async {
        do {
            let metrics = try await verify()
            print("cold_pass_milliseconds=\(metrics.coldMilliseconds)")
            print("second_pass_milliseconds=\(metrics.secondMilliseconds)")
            print("total_bytes=\(metrics.totalBytes)")
            print("installed_bytes=\(metrics.installedBytes)")
        } catch {
            report(error)
            exit(EXIT_FAILURE)
        }
    }

    private static func verify() async throws -> Metrics {
        let application = try applicationURL()
        let info = try infoPlist(at: application)
        let release = try releaseVersion(from: info)
        try requireBundledPayloadMarker(in: info)

        let resources = application.appending(path: "Contents/Resources", directoryHint: .isDirectory)
        let source = Source(environment: [:], bundled: nil, bundledPayload: true,
                            resources: resources, release: release)
        guard case .payload(let payload, _) = source else { throw Failure.payloadSource }
        let sizes = try await payloadSizes(at: payload, release: release)

        let installRoot = try makeInstallDirectory()
        do {
            let metrics = try await runPasses(source: source, root: installRoot, sizes: sizes)
            try verifyCoreVersion(at: installRoot, release: release)
            try FileManager.default.removeItem(at: installRoot)
            return metrics
        } catch {
            cleanUp(installRoot)
            throw error
        }
    }

    private static func applicationURL() throws -> URL {
        guard CommandLine.arguments.count == 2 else { throw Failure.usage }

        let argument = CommandLine.arguments[1]
        let application = URL(fileURLWithPath: argument, isDirectory: true).standardizedFileURL
        guard application.isFileURL, application.pathExtension.lowercased() == "app" else { throw Failure.application }

        var isDirectory: ObjCBool = false
        guard FileManager.default.fileExists(atPath: application.path, isDirectory: &isDirectory),
              isDirectory.boolValue else { throw Failure.application }

        return application
    }

    private static func infoPlist(at application: URL) throws -> [String: Any] {
        let infoURL = application.appending(path: "Contents/Info.plist", directoryHint: .notDirectory)
        do {
            let data = try Data(contentsOf: infoURL)
            let propertyList = try PropertyListSerialization.propertyList(from: data, options: [], format: nil)
            guard let info = propertyList as? [String: Any] else { throw Failure.infoPlist }
            return info
        } catch {
            throw Failure.infoPlist
        }
    }

    private static func releaseVersion(from info: [String: Any]) throws -> String {
        guard let release = info["CFBundleShortVersionString"] as? String,
              !release.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty else { throw Failure.release }

        return release
    }

    private static func requireBundledPayloadMarker(in info: [String: Any]) throws {
        guard let isBundledPayload = info["FreefallBundledPayload"] as? Bool,
              isBundledPayload else { throw Failure.marker }
    }

    private static func makeInstallDirectory() throws -> URL {
        let base = ProcessInfo.processInfo.environment["TMPDIR"] ?? FileManager.default.temporaryDirectory.path
        guard base.hasPrefix("/") else { throw Failure.unexpected }
        let directory = URL(fileURLWithPath: base, isDirectory: true)
            .appending(path: "freefall-offline-verify-\(UUID().uuidString)", directoryHint: .isDirectory)
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: false,
                                                attributes: [.posixPermissions: directoryPermissions])
        return directory
    }

    private static func verifyCoreVersion(at root: URL, release: String) throws {
        let directory = open(root.appending(path: "core").path, O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC)
        guard directory >= 0 else { throw Failure.coreVersion }
        defer { _ = close(directory) }
        let descriptor = openat(directory, "VERSION", O_RDONLY | O_NOFOLLOW | O_NONBLOCK | O_CLOEXEC)
        guard descriptor >= 0 else { throw Failure.coreVersion }
        defer { _ = close(descriptor) }
        var info = stat()
        guard fstat(descriptor, &info) == 0, (info.st_mode & S_IFMT) == S_IFREG,
              info.st_size >= 0, info.st_size <= Int64(maximumVersionBytes) else { throw Failure.coreVersion }
        var buffer = [UInt8](repeating: 0, count: maximumVersionBytes + 1)
        let count = buffer.withUnsafeMutableBytes { read(descriptor, $0.baseAddress, $0.count) }
        guard count >= 0, count <= maximumVersionBytes,
              let version = String(bytes: buffer[0..<count], encoding: .utf8),
              version.trimmingCharacters(in: CharacterSet(charactersIn: "\r\n")) == release else {
            throw Failure.coreVersion
        }
    }

    private static func runPasses(source: Source, root: URL, sizes: [String: Int64]) async throws -> Metrics {
        let cold = try await runPass(source: source, root: root)
        try verifyInstalledSizes(at: root, declared: sizes)
        let installedBytes = try installedSize(at: root)
        let identities = try captureIdentities(in: root)
        let second = try await runPass(source: source, root: root)
        try requireUnchangedIdentities(identities, in: root)
        return Metrics(coldMilliseconds: cold.milliseconds, secondMilliseconds: second.milliseconds,
                       totalBytes: cold.totalBytes, installedBytes: installedBytes)
    }

    private static func captureIdentities(in root: URL) throws -> [String: FileIdentity] {
        var identities: [String: FileIdentity] = [:]
        for identifier in requiredIdentifiers.sorted() {
            identities[identifier] = try fileIdentity(at: root.appending(path: identifier))
        }
        identities[receiptName] = try fileIdentity(at: root.appending(path: receiptName))
        return identities
    }

    private static func requireUnchangedIdentities(_ identities: [String: FileIdentity],
                                                   in root: URL) throws {
        let current = try captureIdentities(in: root)
        guard current == identities else { throw Failure.reuse }
    }

    private static func fileIdentity(at url: URL) throws -> FileIdentity {
        var info = stat()
        guard lstat(url.path, &info) == 0 else { throw Failure.reuse }
        return FileIdentity(device: info.st_dev, inode: info.st_ino, fileType: info.st_mode & S_IFMT)
    }

    private static func runPass(source: Source, root: URL) async throws -> PassSummary {
        let setup = Setup(source: source, root: root)
        setup.chooseExtrasIndividually()
        let started = ProcessInfo.processInfo.systemUptime
        guard let task = setup.start() else { throw Failure.setup }
        await task.value
        let elapsed = ProcessInfo.processInfo.systemUptime - started
        try validate(setup)

        let milliseconds = Int((elapsed * millisecondsPerSecond).rounded())
        return PassSummary(milliseconds: milliseconds, totalBytes: setup.total)
    }

    private static func validate(_ setup: Setup) throws {
        if let issue = setup.failure { throw Failure.setupIssue(issue) }
        guard setup.requiredDone, setup.allDone else { throw Failure.incomplete }

        let required = setup.transfers.filter { $0.item.required }
        guard required.count == requiredIdentifiers.count,
              Set(required.map { $0.item.id }) == requiredIdentifiers,
              required.allSatisfy({ $0.phase == .done }) else { throw Failure.requiredItems }

        let optional = setup.transfers.filter { !$0.item.required }
        guard optional.allSatisfy({ $0.phase == .waiting }) else { throw Failure.requiredItems }
        guard setup.bytesDone == setup.total else { throw Failure.requiredItems }
    }

    private static func payloadSizes(at payload: URL, release: String) async throws -> [String: Int64] {
        let reader = PayloadReader(folder: payload, release: release)
        let sizes: [String: Int64]?
        do {
            sizes = try await reader.unpackedSizes()
        } catch {
            throw Failure.payloadSizes
        }
        guard let sizes else { throw Failure.payloadSizes }

        return sizes
    }

    private static func verifyInstalledSizes(at root: URL, declared: [String: Int64]) throws {
        for identifier in requiredIdentifiers.sorted() {
            guard let expected = declared[identifier] else { throw Failure.payloadSizes }
            let destination = root.appending(path: identifier, directoryHint: .isDirectory)
            guard try regularFileBytes(at: destination) == expected else { throw Failure.installedSizes }
        }
    }

    private static func installedSize(at root: URL) throws -> Int64 {
        try regularFileBytes(at: root)
    }

    private static func regularFileBytes(at root: URL) throws -> Int64 {
        var rootInfo = stat()
        guard lstat(root.path, &rootInfo) == 0, (rootInfo.st_mode & S_IFMT) == S_IFDIR else {
            throw Failure.unexpected
        }
        guard let enumerator = FileManager.default.enumerator(at: root, includingPropertiesForKeys: [.isDirectoryKey]) else {
            throw Failure.unexpected
        }

        var total: Int64 = 0
        while let url = enumerator.nextObject() as? URL {
            var info = stat()
            guard lstat(url.path, &info) == 0 else { throw Failure.unexpected }
            let fileType = info.st_mode & S_IFMT
            if fileType == S_IFLNK {
                enumerator.skipDescendants()
                continue
            }
            if fileType == S_IFREG { total += Int64(info.st_size) }
        }

        return total
    }

    private static func cleanUp(_ root: URL) {
        do {
            try FileManager.default.removeItem(at: root)
        } catch {
            report(Failure.unexpected)
        }
    }

    private static func report(_ error: Error) {
        let code = (error as? Failure)?.code ?? Failure.unexpected.code
        let message = "verification failed: \(code)\n"
        message.withCString { pointer in
            _ = Darwin.write(STDERR_FILENO, pointer, strlen(pointer))
        }
    }
}
