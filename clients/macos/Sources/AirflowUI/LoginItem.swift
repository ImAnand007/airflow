/// Whether the app opens when the person logs in. macOS owns the answer.
public protocol LoginItem: AnyObject {
    /// Whether the login item is on now.
    var isEnabled: Bool { get }
    /// Turns it on or off.
    func setEnabled(_ enabled: Bool) throws
}
