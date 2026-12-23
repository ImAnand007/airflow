import Foundation
import SwiftUI

private enum Words {
    static let budget = Phrase("Monthly API budget", "Presupuesto mensual de API")
    static let usage = Phrase("Used %@ of %@. Warning at %@%%.", "Usados %@ de %@. Aviso al %@ %%.")
    static let unlimited = Phrase("API calls have no limit by month. The limit of each request is in Behavior.",
                                  "Las llamadas a la API no tienen límite por mes. El de cada pedido está en "
                                      + "Comportamiento.")
    static let none = Phrase("No limit", "Sin límite")
    static let change = Phrase("Change", "Cambiar")
}

private enum Metrics {
    static let trackWidth: CGFloat = 120
    static let trackHeight: CGFloat = 6
    static let trackRadius: CGFloat = 3
    static let trailingGap: CGFloat = 10
    static let buttonHeight: CGFloat = 34
}

/// What the month spent of the limit the planner stops at.
struct BudgetCard: View {
    let strings: Strings
    let limitDollars: Double
    let alertPercent: Int
    let spent: Double
    let warned: Bool
    let change: () -> Void
    @Environment(\.colorScheme) private var scheme

    var body: some View {
        SettingsCard {
            SettingsRow(strings(Words.budget), hint: hint, last: true) {
                HStack(spacing: Metrics.trailingGap) {
                    if limitDollars > 0 { bar }
                    Button(title, action: change).buttonStyle(SoftButton(height: Metrics.buttonHeight))
                }
            }
        }
    }

    var title: String {
        let limit = limitDollars > 0 ? Amounts.money(limitDollars, strings) : strings(Words.none)

        return limit + " · " + strings(Words.change)
    }

    var hint: String {
        guard limitDollars > 0 else { return strings(Words.unlimited) }

        return String(format: strings(Words.usage), Amounts.money(spent, strings),
               Amounts.plain(limitDollars, strings), String(alertPercent))
    }

    private var fraction: Double {
        guard limitDollars > 0 else { return 0 }

        return min(1, max(0, spent / limitDollars))
    }

    private var bar: some View {
        let palette = Palette(scheme)
        let shape = RoundedRectangle(cornerRadius: Metrics.trackRadius)

        return shape.fill(palette.shade.opacity(Design.Alpha.track))
            .frame(width: Metrics.trackWidth, height: Metrics.trackHeight)
            .overlay(alignment: .leading) {
                shape.fill(warned ? palette.failure : Design.accent)
                    .frame(width: Metrics.trackWidth * fraction, height: Metrics.trackHeight)
            }
    }
}
