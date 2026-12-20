import FreefallProtocol
import SwiftUI

private enum Words {
    static let budget = Phrase("Monthly API budget", "Presupuesto mensual de API")
    static let save = Phrase("Save changes", "Guardar cambios")
    static let cancel = Phrase("Cancel", "Cancelar")
}

private enum Metrics {
    static let width: CGFloat = 520
    static let fieldWidth: CGFloat = 120
    static let maximumDollars = 1_000_000.0
}

/// The limit of the month and the point where the planner warns about it.
struct BudgetSheet: View {
    let strings: Strings
    let policy: IntelligencePolicy
    let save: (IntelligencePolicy) -> Void
    let cancel: () -> Void
    @State private var dollars = 0.0
    @State private var alert = 80
    @Environment(\.snapshot) private var snapshot
    @Environment(\.colorScheme) private var scheme

    var body: some View {
        VStack(alignment: .leading, spacing: SettingsDesign.pageGap) {
            Text(strings(Words.budget)).figtree(Design.TypeSize.tab, .semibold)
            SettingsCard {
                SettingsRow(strings.intelligence(.limit)) { amount }
                SettingsRow(strings.intelligence(.alert), last: true) { percents }
            }
            Text(strings.intelligence(.limitNote)).figtree(SettingsDesign.rowHint)
                .lineHeight(SettingsDesign.rowHintLineHeight, size: SettingsDesign.rowHint)
                .foregroundStyle(Palette(scheme).muted).fixedSize(horizontal: false, vertical: true)
            HStack {
                Button(strings(Words.cancel), action: cancel).buttonStyle(SoftButton())
                Button(strings(Words.save), action: commit).buttonStyle(Press(primary: true)).disabled(!isValid)
            }
        }
        .padding(SettingsDesign.contentPadding).frame(width: Metrics.width)
        .onAppear(perform: load)
    }

    @ViewBuilder private var amount: some View {
        if snapshot {
            Text(Amounts.money(dollars, strings)).figtree(SettingsDesign.rowTitle, .medium)
        } else {
            TextField("USD", value: $dollars, format: .number.precision(.fractionLength(0...2)))
                .textFieldStyle(.roundedBorder).labelsHidden().frame(width: Metrics.fieldWidth)
        }
    }

    private var percents: some View {
        SettingsSegmented(label: strings.intelligence(.alert), options: alertOptions, selection: alert) {
            alert = $0
        }
        .disabled(dollars == 0)
    }

    private var alertOptions: [(value: Int, title: String)] {
        [50, 75, 80, 90, 100].map { ($0, "\($0)%") }
    }

    private var isValid: Bool {
        dollars.isFinite && (0...Metrics.maximumDollars).contains(dollars)
    }

    private func load() {
        dollars = Double(policy.limitCents) / 100
        alert = policy.alertPercent
    }

    private func commit() {
        var updated = policy
        updated.limitCents = Int((dollars * 100).rounded())
        updated.alertPercent = alert
        save(updated)
    }
}
