import FreefallProtocol
import SwiftUI

package struct Preferences: View {
    let guide: Guide
    @Environment(\.colorScheme) private var scheme
    @Environment(\.snapshot) private var snapshot
    private var palette: Palette { Palette(scheme) }
    private var strings: Strings { guide.strings }
    private let tabs: [Copy] = [.general, .planner, .privacy, .profile, .models, .notes, .usage, .about]
    private let hints: [Copy] = [.generalHint, .plannerHint, .privacyHint, .profileHint, .modelsHint]
    @State private var kind: PrivacyKind = .app
    @State private var entry = ""

    package init(_ guide: Guide) { self.guide = guide }

    package var body: some View {
        HStack(alignment: .top, spacing: 0) {
            sidebar
            VStack(alignment: .leading, spacing: Design.Space.section) {
                VStack(alignment: .leading, spacing: Design.Space.compact) {
                    Text(strings.copy(tabs[guide.tab])).figtree(Design.TypeSize.tab, .semibold).tracking(
                        Design.TypeSize.tab * Design.largeTracking)
                    if guide.tab < hints.count {
                        Text(strings.copy(hints[guide.tab])).figtree(Design.TypeSize.row).lineHeight(
                            Design.settingsLineHeight, size: Design.TypeSize.row
                        ).foregroundStyle(palette.muted)
                    }
                }
                switch guide.tab {
                case 0: General(guide: guide)
                case 1: Planner(guide: guide)
                case 2:
                    if snapshot {
                        privacy
                    } else {
                        ScrollView { privacy.frame(maxWidth: .infinity, alignment: .leading) }
                    }
                case 3: profile
                case 4:
                    if snapshot {
                        Models(guide: guide)
                    } else {
                        ScrollView { Models(guide: guide).frame(maxWidth: .infinity, alignment: .leading) }
                    }
                case 5:
                    if snapshot {
                        NotesSection(guide: guide)
                    } else {
                        ScrollView { NotesSection(guide: guide).frame(maxWidth: .infinity, alignment: .leading) }
                    }
                case 6: UsageDashboard(strings: strings)
                default: about
                }
            }.frame(maxWidth: .infinity, alignment: .leading).padding(.vertical, Design.Space.top).padding(
                .horizontal, Design.Space.content)
        }.frame(width: Design.preferences.width, height: Design.preferences.height).glass(Design.settingsRadius)
    }

    private var sidebar: some View {
        VStack(alignment: .leading, spacing: Design.Space.caption) {
            Brand().padding(.horizontal, Design.Space.group).padding(.top, Design.Space.control).padding(
                .bottom, Design.Space.control)
            ForEach([0, 1, 6, 2, 3, 4, 5, 7], id: \.self) { index in
                let current = index == guide.tab
                Button {
                    guide.tab = index
                } label: {
                    Text(strings.copy(tabs[index])).figtree(Design.TypeSize.body, current ? .semibold : .medium)
                        .padding(.horizontal, Design.Space.group).frame(maxWidth: .infinity, alignment: .leading).frame(
                            height: Design.control
                        )
                        .background(
                            palette.shade.opacity(current ? Design.Alpha.divider : 0),
                            in: RoundedRectangle(cornerRadius: Design.fieldRadius)
                        )
                        .contentShape(Rectangle())
                }
            }
            Spacer()
        }.padding(.horizontal, Design.Space.section).padding(.top, Design.Space.top).padding(
            .bottom, Design.Space.sidebar
        ).frame(
            width: Design.sidebar
        )
        .overlay(alignment: .trailing) { palette.shade.opacity(Design.Alpha.divider).frame(width: 1) }
    }

    private var privacy: some View {
        let labels: [Copy] = [.banks, .government, .mail, .messages, .passwords, .terminal]
        return VStack(alignment: .leading, spacing: Design.Space.section) {
            HStack(spacing: Design.Space.actions) {
                ForEach(labels, id: \.self) { label in
                    Text(strings.copy(label)).figtree(Design.TypeSize.detail).padding(.horizontal, Design.Space.group)
                        .frame(height: Design.chipHeight)
                        .background(palette.shade.opacity(Design.Alpha.chip), in: Capsule())
                }
            }
            if let settings = guide.status.settings {
                privateList(settings.privateApps, kind: .app)
                privateList(settings.privateSites, kind: .site)
                addPrivate
                SettingRow(title: strings.copy(.browserCommands), hint: strings.copy(.browserCommandsHint)) {
                    Flip(on: settings.browserCommands, label: strings.copy(.browserCommands)) {
                        select(\.browserCommands, !settings.browserCommands)
                    }
                }
                SettingRow(title: strings.copy(.history), hint: strings.copy(.historyHint)) {
                    HStack(spacing: Design.Space.group) {
                        historyStatus
                        Button(strings.copy(.clearHistory), action: clearHistory)
                            .buttonStyle(Press(height: Design.compactButton))
                            .disabled(guide.status.historyClear == .clearing)
                    }
                }
            }
        }
    }

    @ViewBuilder private var historyStatus: some View {
        switch guide.status.historyClear {
        case .idle:
            EmptyView()
        case .clearing:
            Text(strings.copy(.clearingHistory)).figtree(Design.TypeSize.caption).foregroundStyle(palette.muted)
        case .failed:
            Text(strings.copy(.clearHistoryFailed)).figtree(Design.TypeSize.caption).foregroundStyle(palette.failure)
        case .cleared(let summary):
            Text(summary.entries == 0 ? strings.copy(.nothingCleared)
                 : strings.copy(.cleared(summary.entries)))
                .figtree(Design.TypeSize.caption).foregroundStyle(palette.muted)
        }
    }

    private var addPrivate: some View {
        VStack(alignment: .leading, spacing: Design.Space.compact) {
            HStack(spacing: Design.Space.actions) {
                Picker("", selection: $kind) {
                    Text(strings.copy(.privateApp)).tag(PrivacyKind.app)
                    Text(strings.copy(.privateSite)).tag(PrivacyKind.site)
                }.pickerStyle(.segmented).labelsHidden().frame(width: Design.compactButton * 2)
                Group {
                    if snapshot {
                        Text(entry.isEmpty ? strings.copy(.privatePlaceholder) : entry)
                    } else {
                        TextField(strings.copy(.privatePlaceholder), text: $entry).textFieldStyle(.plain)
                    }
                }.padding(.horizontal, Design.Space.group).frame(maxWidth: .infinity, alignment: .leading).frame(
                    height: Design.compactButton
                )
                .background(palette.paper.opacity(Design.Alpha.field), in: RoundedRectangle(cornerRadius: Design.fieldRadius))
                Button(strings.copy(.add), action: addEntry)
                    .buttonStyle(Press(height: Design.compactButton))
                    .disabled(entry.trimmingCharacters(in: .whitespaces).isEmpty)
            }
            Text(strings.copy(.privateHint)).figtree(Design.TypeSize.caption).foregroundStyle(palette.muted)
        }
    }

    private func privateList(_ values: [String], kind: PrivacyKind) -> some View {
        ForEach(values, id: \.self) { value in
            HStack(spacing: Design.Space.actions) {
                Text(strings.copy(kind == .app ? .privateApp : .privateSite))
                    .figtree(Design.TypeSize.detail, .semibold).foregroundStyle(palette.muted)
                Text(verbatim: value).figtree(Design.TypeSize.body)
                Spacer(minLength: 0)
                Button(strings.copy(.remove)) {
                    Task { await guide.removePrivate(kind, value) }
                }.buttonStyle(.plain).foregroundStyle(palette.muted).figtree(Design.TypeSize.detail, .medium)
            }.frame(minHeight: Design.menuRowHeight)
        }
    }

    private func addEntry() {
        let value = entry
        entry = ""
        Task { await guide.addPrivate(kind, value) }
    }

    private func clearHistory() {
        Task { await guide.clearHistory() }
    }

    private func select(_ field: WritableKeyPath<Changes, Bool?>, _ value: Bool) {
        Task { await guide.select(Changes(field, value)) }
    }

    private var profile: some View {
        VStack(alignment: .leading) {
            LazyVGrid(
                columns: Array(repeating: GridItem(.flexible(), spacing: Design.Space.group), count: 2),
                spacing: Design.Space.group
            ) {
                ForEach(Profile.Field.allCases, id: \.self) { field in
                    VStack(alignment: .leading, spacing: Design.Space.compact) {
                        Text(strings.copy(field.label)).figtree(Design.TypeSize.caption, .semibold).foregroundStyle(
                            palette.copy)
                        input(field)
                    }
                }
            }
            if guide.profileError { Text(strings.copy(.fileError)).foregroundStyle(.red) }
        }
    }

    @ViewBuilder private func input(_ field: Profile.Field) -> some View {
        let binding = Binding(
            get: { guide.profile[field] },
            set: { text in
                guide.profile[field] = text
                guide.save?(guide.profile)
            })
        let shape = RoundedRectangle(cornerRadius: Design.fieldRadius)
        Group {
            if snapshot {
                Text(binding.wrappedValue)
            } else {
                TextField("", text: binding).textFieldStyle(.plain).accessibilityLabel(strings.copy(field.label))
            }
        }.padding(.horizontal, Design.Space.group).frame(maxWidth: .infinity, alignment: .leading).frame(
            height: Design.control
        )
        .background(palette.paper.opacity(Design.Alpha.field), in: shape).overlay(
            shape.strokeBorder(palette.shade.opacity(Design.Alpha.border)))
    }

    private var about: some View {
        let version = Bundle.main.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String ?? "0.2.0"
        return VStack(alignment: .leading, spacing: Design.Space.section) {
            Logo(Design.aboutLogo)
            VStack(alignment: .leading, spacing: Design.Space.detail) {
                Text(Design.brand).figtree(Design.TypeSize.product, .semibold).tracking(-0.4)
                Text(String(format: strings.copy(.version), version)).figtree(Design.TypeSize.row).foregroundStyle(
                    palette.muted)
            }
            Text(strings.copy(.aboutHint)).figtree(Design.TypeSize.row).lineHeight(
                Design.welcomeLineHeight, size: Design.TypeSize.row
            ).foregroundStyle(palette.copy).frame(maxWidth: Design.aboutWidth, alignment: .leading)
            Button(strings.copy(.tour)) { guide.showTour?() }.buttonStyle(Press())
        }
    }
}

struct SettingRow<Control: View>: View {
    let title: String
    var hint: String = ""
    var hintLines: Int? = nil
    @ViewBuilder let control: () -> Control
    @Environment(\.colorScheme) private var scheme

    var body: some View {
        HStack(spacing: Design.Space.control) {
            VStack(alignment: .leading, spacing: Design.Space.caption) {
                Text(title).figtree(Design.TypeSize.body, .medium)
                if !hint.isEmpty {
                    Text(hint).figtree(Design.TypeSize.caption).foregroundStyle(Palette(scheme).muted)
                        .lineLimit(hintLines).minimumScaleFactor(0.9)
                }
            }
            Spacer(minLength: 0)
            control()
        }.padding(.vertical, Design.Space.compact).frame(minHeight: Design.settingHeight)
            .overlay(alignment: .bottom) { Palette(scheme).shade.opacity(Design.Alpha.divider).frame(height: 1) }
    }
}
