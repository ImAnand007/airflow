import FreefallProtocol

/// The behavior settings the page draws, using the shipped defaults while the core is away.
struct BehaviorValues {
    let isConnected: Bool
    let background: Bool
    let showTargets: Bool
    let browserCommands: Bool
    let speakReplies: Bool

    init(_ settings: FreefallProtocol.Settings?) {
        isConnected = settings != nil
        background = settings?.background ?? true
        showTargets = settings?.showTargets ?? true
        browserCommands = settings?.browserCommands ?? false
        speakReplies = settings?.speakReplies ?? true
    }
}
