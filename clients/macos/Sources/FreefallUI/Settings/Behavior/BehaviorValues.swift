import FreefallProtocol

/// The behavior settings the page draws, using the shipped defaults while the core is away.
struct BehaviorValues {
    let isConnected: Bool
    let background: Bool
    let showTargets: Bool
    let speakReplies: Bool
    let mostUsd: Double

    init(_ settings: FreefallProtocol.Settings?) {
        isConnected = settings != nil
        background = settings?.background ?? true
        showTargets = settings?.showTargets ?? true
        speakReplies = settings?.speakReplies ?? true
        mostUsd = settings?.mostUsd ?? SpendingLimit.shipped
    }
}
