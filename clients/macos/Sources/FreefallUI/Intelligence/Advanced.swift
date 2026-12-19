import FreefallProtocol
import SwiftUI

struct AdvancedOptions: View {
    let strings: Strings
    let active: Account
    let states: [Account: ConnectionState]
    let saved: IntelligencePolicy
    let apply: (IntelligencePolicy) -> Void
    @State private var draft = IntelligencePolicy()
    @State private var expanded = false
    @State private var dollars = 0.0

    private var isGeminiLiveCompatible: Bool {
        draft.primary == .gemini && draft.model.isEmpty && draft.fallback == .none && dollars == 0
    }

    @ViewBuilder private var geminiLive: some View {
        Toggle(strings.intelligence(.geminiLive), isOn: $draft.geminiLive)
            .disabled(!draft.geminiLive && !isGeminiLiveCompatible)
        Text(strings.intelligence(.geminiLiveNote)).foregroundStyle(.secondary)
            .fixedSize(horizontal: false, vertical: true)
        if !isGeminiLiveCompatible {
            Text(strings.intelligence(.geminiLiveRequirements)).foregroundStyle(.secondary)
                .fixedSize(horizontal: false, vertical: true)
        }
    }

    @ViewBuilder private var routing: some View {
        Text(strings.intelligence(.routingNote)).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
        model(.complex, $draft.complexModel)
        model(.visual, $draft.visualModel)
        Toggle(strings.intelligence(.recover), isOn: $draft.allowRecovery)
        if draft.allowRecovery { model(.recovery, $draft.recoveryModel) }
        Toggle(strings.intelligence(.reasoning), isOn: $draft.reasoning)
        Toggle(strings.intelligence(.adaptive), isOn: $draft.adaptive)
    }

    private func model(_ label: IntelligenceLabel, _ choice: Binding<String>) -> some View {
        Picker(strings.intelligence(label), selection: choice) {
            Text(strings.intelligence(.automatic)).tag("")
            ForEach(active.models, id: \.self) { name in
                if label != .visual || name != "deepseek/deepseek-v4-pro" {
                    Text(verbatim: name).tag(name)
                }
            }
        }
    }

    var body: some View {
        VStack(alignment: .leading, spacing: Design.Space.inline) {
            Button {
                expanded.toggle()
            } label: {
                HStack {
                    Text(strings.intelligence(.advanced)).figtree(Design.TypeSize.body, .semibold)
                    Spacer()
                    Image(systemName: expanded ? "chevron.down" : "chevron.right").font(.caption)
                }
                .frame(maxWidth: .infinity, minHeight: Design.compactButton)
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .accessibilityValue(strings.intelligence(expanded ? .expanded : .collapsed))
            if expanded { options }
        }
        .onChange(of: saved, initial: true) {
            draft = saved
            draft.select(active)
            dollars = Double(draft.limitCents) / 100
        }
    }

    private var options: some View {
        VStack(alignment: .leading, spacing: Design.Space.inline) {
            if active.requiresKey {
                Picker(strings.intelligence(.model), selection: $draft.model) {
                    Text(strings.intelligence(.automatic)).tag("")
                    ForEach(active.models, id: \.self) { Text($0).tag($0) }
                }.disabled(draft.geminiLive)
                if draft.model.isEmpty {
                    Picker(strings.intelligence(.profile), selection: $draft.profile) {
                        Text(strings.intelligence(.fast)).tag("fast")
                        Text(strings.intelligence(.balanced)).tag("balanced")
                        Text(strings.intelligence(.precise)).tag("precise")
                    }.pickerStyle(.segmented)
                    if active == .key && draft.profile == "balanced" { routing }
                }
                if active == .key {
                    Toggle(strings.intelligence(.latencyRouting), isOn: $draft.latencyRouting)
                    Text(strings.intelligence(.latencyRoutingNote)).foregroundStyle(.secondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
            Picker(strings.intelligence(.backup), selection: $draft.fallback) {
                Text(strings.text(.none)).tag(Account.none)
                ForEach(Account.subscriptions + Account.gateways, id: \.self) { account in
                    if active != account && (states[account] == .connected || draft.fallback == account) {
                        Text(strings.name(account)).tag(account)
                    }
                }
            }.disabled(draft.geminiLive)
            Text(strings.intelligence(.backupNote)).foregroundStyle(.secondary)
            HStack {
                Text(strings.intelligence(.limit))
                TextField("USD", value: $dollars, format: .number.precision(.fractionLength(0...2)))
                    .frame(width: 85).textFieldStyle(.roundedBorder).disabled(draft.geminiLive)
                Picker(strings.intelligence(.alert), selection: $draft.alertPercent) {
                    ForEach([50, 75, 80, 90, 100], id: \.self) { Text("\($0)%").tag($0) }
                }.disabled(dollars == 0 || draft.geminiLive)
            }
            Text(strings.intelligence(.limitNote)).foregroundStyle(.secondary)
            if active == .gemini { geminiLive }
            Button(strings.intelligence(.save)) {
                draft.limitCents = Int((dollars * 100).rounded())
                apply(draft)
            }.buttonStyle(Press(primary: true, height: Design.compactButton))
                .disabled(!dollars.isFinite || !(0...1_000_000).contains(dollars) ||
                          (draft.geminiLive && !isGeminiLiveCompatible))
        }.figtree(Design.TypeSize.caption).padding(.vertical, Design.Space.inline)
    }
}
