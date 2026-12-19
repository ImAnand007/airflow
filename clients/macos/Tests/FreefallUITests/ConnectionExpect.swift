import FreefallUI
import Testing

@MainActor
func expectConnectionError(_ expected: ConnectionError, performing body: () async throws -> Void) async {
    do {
        try await body()
        Issue.record("Expected \(expected) but no error was thrown")
    } catch let error as ConnectionError {
        #expect(error == expected)
    } catch {
        Issue.record("Expected \(expected) but got \(error)")
    }
}
