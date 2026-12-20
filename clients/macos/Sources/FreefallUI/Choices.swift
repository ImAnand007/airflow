import FreefallProtocol
import SwiftUI

struct General: View {
    let guide: Guide
    @Environment(\.colorScheme) private var scheme
    @Environment(\.snapshot) private var snapshot
    private var strings: Strings { guide.strings }

    var body: some View {
        VStack(spacing: 0) {
            if let settings = guide.status.settings {
                SettingRow(title: strings.text(.language)) { languages(settings) }
                ActivationControl(guide: guide)
                if settings.activation == .hold {
                    SettingRow(title: strings.text(.key), hint: strings.copy(.holdHint)) {
                        let label = strings.name(settings.holdKey) + " · " + strings.copy(.change)
                        Group {
                            if snapshot { Text(label).figtree(Design.TypeSize.body, .medium) } else { keyMenu(label) }
                        }.padding(.horizontal, Design.Space.control).frame(height: Design.compactButton)
                            .background(
                                Palette(scheme).paper.opacity(Design.Alpha.button),
                                in: RoundedRectangle(cornerRadius: Design.buttonRadius)
                            )
                            .overlay(
                                RoundedRectangle(cornerRadius: Design.buttonRadius).strokeBorder(
                                    Palette(scheme).shade.opacity(Design.Alpha.border)))
                    }
                }
                SettingRow(title: strings.copy(.mode), hint: modeHint(settings.mode)) {
                    Picker("", selection: Binding(get: { settings.mode }, set: { chooseMode($0) })) {
                        Text(strings.copy(.modeAct)).tag(Mode.act)
                        Text(strings.copy(.modeGuide)).tag(Mode.guide)
                    }.pickerStyle(.segmented).labelsHidden().frame(width: Design.compactButton * 2)
                }
                SettingRow(title: strings.copy(.launchAtLogin)) {
                    Flip(on: guide.launchAtLogin, label: strings.copy(.launchAtLogin)) {
                        guide.setLaunchAtLogin(!guide.launchAtLogin)
                    }
                }
                SettingRow(title: strings.copy(.background), hint: strings.copy(.backgroundHint)) {
                    Flip(on: settings.background, label: strings.copy(.background)) {
                        select(\.background, !settings.background)
                    }
                }
                SettingRow(title: strings.copy(.showTargets), hint: strings.copy(.showTargetsHint)) {
                    Flip(on: settings.showTargets, label: strings.copy(.showTargets)) {
                        select(\.showTargets, !settings.showTargets)
                    }
                }
                SettingRow(title: strings.copy(.look), hint: strings.copy(.lookHint), hintLines: 1) {
                    Flip(on: settings.look, label: strings.copy(.look)) {
                        select(\.look, !settings.look)
                    }
                }
                SettingRow(title: strings.copy(.lookAlways), hint: strings.copy(.lookAlwaysHint)) {
                    Flip(on: settings.lookAlways, label: strings.copy(.lookAlways)) {
                        select(\.lookAlways, !settings.lookAlways)
                    }
                }
                SettingRow(title: strings.copy(.speakReplies), hint: strings.copy(.speakRepliesHint)) {
                    Flip(on: settings.speakReplies, label: strings.copy(.speakReplies)) {
                        select(\.speakReplies, !settings.speakReplies)
                    }
                }
            } else {
                Text(guide.progress.title)
            }
        }
    }

    private func select(_ field: WritableKeyPath<Changes, Bool?>, _ value: Bool) {
        Task { await guide.select(Changes(field, value)) }
    }

    private func chooseMode(_ value: Mode) {
        Task { await guide.select(Changes(\.mode, value)) }
    }

    private func modeHint(_ mode: Mode) -> String {
        strings.copy(mode == .guide ? .modeGuideHint : .modeActHint)
    }

    private func keyMenu(_ label: String) -> some View {
        Menu {
            ForEach(HoldKey.allCases, id: \.self) { key in
                Button(strings.name(key)) {
                    var changes = Changes(\.holdKey, key)
                    changes.activation = .hold
                    Task { await guide.select(changes) }
                }
            }
        } label: {
            Text(label).figtree(Design.TypeSize.body, .medium)
        }.menuStyle(.borderlessButton).menuIndicator(.hidden).fixedSize()
    }

    private func languages(_ settings: FreefallProtocol.Settings) -> some View {
        let preference = Preference.languages(
            guide.status.capabilities?.languages ?? ["es", "en"], selected: settings.language, strings: strings)
        let label = preference.choices.first(where: \.checked)?.title ?? strings.name(settings.language)
        return Group {
            if snapshot {
                Text(label).figtree(Design.TypeSize.body, .medium)
            } else {
                languageMenu(preference, label: label)
            }
        }.padding(.horizontal, Design.Space.control).frame(height: Design.compactButton)
            .background(
                Palette(scheme).paper.opacity(Design.Alpha.button),
                in: RoundedRectangle(cornerRadius: Design.buttonRadius)
            )
            .overlay(
                RoundedRectangle(cornerRadius: Design.buttonRadius).strokeBorder(
                    Palette(scheme).shade.opacity(Design.Alpha.border)))
    }

    private func languageMenu(_ preference: Preference, label: String) -> some View {
        Menu {
            if let automatic = preference.choices.first {
                Button(automatic.title) { choose(automatic.changes) }
                Divider()
            }
            ForEach(preference.choices.dropFirst(), id: \.title) { choice in
                Button(choice.title) { choose(choice.changes) }
            }
        } label: {
            Text(label).figtree(Design.TypeSize.body, .medium)
        }.menuStyle(.borderlessButton).menuIndicator(.hidden).fixedSize()
    }

    private func choose(_ changes: Changes) {
        Task { await guide.select(changes) }
    }
}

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
