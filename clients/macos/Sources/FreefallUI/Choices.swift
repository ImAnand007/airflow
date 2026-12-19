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
            } else {
                Text(guide.progress.title)
            }
        }
    }

    private func select(_ field: WritableKeyPath<Changes, Bool?>, _ value: Bool) {
        Task { await guide.select(Changes(field, value)) }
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
        let codes = guide.status.capabilities?.languages ?? ["es", "en"]
        return HStack(spacing: 0) {
            ForEach(codes.filter { $0 != "auto" } + ["auto"], id: \.self) { code in
                Button {
                    Task { await guide.select(Changes(\.language, code)) }
                } label: {
                    Text(code == "auto" ? strings.text(.automatic) : Strings(language: code).name(code))
                        .figtree(Design.TypeSize.detail, .medium).padding(.horizontal, Design.Space.section).frame(
                            height: Design.segmentHeight
                        )
                        .background(
                            settings.language == code ? Palette(scheme).paper : .clear,
                            in: RoundedRectangle(cornerRadius: Design.segmentRadius))
                }
            }
        }.padding(Design.Space.segment).background(
            Palette(scheme).shade.opacity(Design.Alpha.divider), in: RoundedRectangle(cornerRadius: Design.fieldRadius))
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
        }
    }
}
