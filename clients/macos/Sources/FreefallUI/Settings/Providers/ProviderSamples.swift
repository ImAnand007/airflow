/// Connection state the offline renderer draws, set by the plate; the app reads the keychain instead.
@MainActor
package enum ProviderSamples {
    /// Connection state per account name, empty outside the renderer.
    package static var connections: [String: ConnectionState] = [:]
}
