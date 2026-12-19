import Foundation
import FreefallUI
import Testing

@Suite struct ConnectionBinaryTests {
    @Test func binaryLocatorChecksMacFoldersThroughItsExecutableCheck() {
        let locator = SystemBinaryLocator(
            environment: ["PATH": "/custom/bin"],
            homeDirectory: URL(fileURLWithPath: "/Users/example"),
            isExecutable: { $0 == "/opt/homebrew/bin/claude" }
        )

        #expect(locator.locate("claude") == "/opt/homebrew/bin/claude")
        #expect(locator.locate("codex") == nil)
        #expect(locator.locate("../claude") == nil)
    }
}
