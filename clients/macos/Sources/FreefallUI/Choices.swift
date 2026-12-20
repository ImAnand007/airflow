import FreefallProtocol

extension Guide {
    var selectedPlanner: Account {
        guard let settings = status.settings else {
            return planner.choices.first(where: \.checked)?.changes.account ?? .auto
        }
        if settings.cloud == .off { return .none }
        if settings.account != .auto { return settings.account }
        guard let accounts = status.capabilities?.accounts else { return .auto }
        if accounts.key { return .key }
        if accounts.claude { return .claude }
        if accounts.chatgpt { return .chatgpt }
        return .none
    }

    func accountTitle(_ account: Account) -> String {
        switch account {
        case .claude: strings.copy(.claude)
        case .chatgpt: strings.copy(.chatGPT)
        case .key, .gemini, .vercel: strings.name(account)
        case .none: strings.copy(.local)
        case .auto: strings.text(.automatic)
        default: strings.name(account)
        }
    }
}
