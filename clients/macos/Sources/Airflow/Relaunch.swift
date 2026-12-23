import Foundation

/// Opens this app again once the running copy has ended.
struct Relaunch {
    private static let script = #"while /bin/kill -0 "$1" 2>/dev/null; do /bin/sleep 0.2; done; exec /usr/bin/open "$2""#
    let bundle: URL
    let processIdentifier: Int32

    /// The app of a bundle, nil for a bare executable, which nothing can open again as it was.
    init?(bundle: URL, processIdentifier: Int32) {
        guard bundle.pathExtension == "app" else { return nil }

        self.bundle = bundle
        self.processIdentifier = processIdentifier
    }

    /// The arguments of the shell that waits; the path and the number travel apart from the script.
    var arguments: [String] {
        ["-c", Self.script, "airflow-reopen", String(processIdentifier), bundle.path(percentEncoded: false)]
    }

    /// Leaves the waiting shell running.
    func start() throws {
        let shell = Process()
        shell.executableURL = URL(filePath: "/bin/sh")
        shell.arguments = arguments
        shell.standardInput = FileHandle.nullDevice
        shell.standardOutput = FileHandle.nullDevice
        shell.standardError = FileHandle.nullDevice
        try shell.run()
    }
}
