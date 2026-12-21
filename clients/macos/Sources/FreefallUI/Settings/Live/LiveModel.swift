import FreefallCore
import FreefallProtocol

struct LiveStatusModel: Equatable, Sendable {
    let selected: Conversation
    let isFailed: Bool
    let failureReason: String?
    let failureOffersProviders: Bool
    let retryConversation: Conversation?
    let isServiceOff: Bool
    let serviceNotice: String?

    init(_ status: CoreStatus, strings: Strings) {
        let settings = status.settings
        let conversation = settings?.conversation ?? .off
        let failed = settings?.conversationFailed == true && conversation != .off
        let serviceOff = status.state == .stopped && status.issue == nil

        selected = conversation
        isFailed = failed
        failureReason = failed ? LiveWarnings.inlineReason(for: status.warning, strings: strings) : nil
        failureOffersProviders = failed ? LiveWarnings.offersProviders(for: status.warning) : false
        retryConversation = failed ? conversation : nil
        isServiceOff = serviceOff
        serviceNotice = serviceOff ? strings.liveServiceOffNotice : nil
    }
}

enum LiveChoiceDecision: Equatable, Sendable {
    case select(Conversation)
    case missingKey(Conversation)
}

func liveChoiceDecision(for conversation: Conversation, vendors: [Vendor]) -> LiveChoiceDecision {
    guard conversation != .off else { return .select(.off) }

    let isUsable = vendors.contains { $0.name == conversation.rawValue && $0.usable }
    return isUsable ? .select(conversation) : .missingKey(conversation)
}

struct LiveRetryPlan: Equatable, Sendable {
    let conversation: Conversation
    let dismissWarning: Bool

    var changes: Changes { Changes(\.conversation, conversation) }
}

func liveRetryPlan(for status: CoreStatus) -> LiveRetryPlan? {
    guard let settings = status.settings, settings.conversation != .off,
          settings.conversationFailed else { return nil }

    let dismissWarning = status.warning.map(LiveWarnings.isLiveWarning) ?? false
    return LiveRetryPlan(conversation: settings.conversation, dismissWarning: dismissWarning)
}

@MainActor
@discardableResult
func chooseLiveConversation(_ guide: Guide, _ conversation: Conversation) async -> LiveChoiceDecision {
    let decision = liveChoiceDecision(for: conversation, vendors: guide.vendors)
    guard case .select(let selected) = decision else { return decision }

    if let warning = guide.status.warning, LiveWarnings.isLiveWarning(warning) {
        guide.dismissWarning()
        await Task.yield()
    }

    await guide.select(Changes(\.conversation, selected))
    return decision
}

@MainActor
@discardableResult
func retryLiveConversation(_ guide: Guide) async -> LiveRetryPlan? {
    guard let plan = liveRetryPlan(for: guide.status) else { return nil }

    if plan.dismissWarning {
        guide.dismissWarning()
        await Task.yield()
    }

    await guide.select(plan.changes)
    return plan
}
