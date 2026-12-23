import AirflowProtocol
import SwiftUI

/// The most money one request may spend, chosen from a few amounts.
struct SpendingLimitRow: View {
    let strings: Strings
    let dollars: Double
    let select: (Double) -> Void

    var body: some View {
        SettingsRow(strings(SpendingLimitCopy.title), hint: strings(SpendingLimitCopy.hint), last: true) {
            SettingsMenu(label: strings(SpendingLimitCopy.title),
                         options: SpendingLimitChoices.options(including: dollars, strings: strings),
                         selection: dollars, select: select)
        }
    }
}

enum SpendingLimitChoices {
    private static let amounts: [Double] = [1, 5, 10, 25]

    /// The amounts offered, with a saved amount that is not one of them kept in its place, then no limit.
    static func options(including current: Double, strings: Strings) -> [(value: Double, title: String)] {
        let offered = Set(amounts + [current]).subtracting([SpendingLimit.none]).sorted()

        return offered.map { (value: $0, title: Amounts.money($0, strings)) }
            + [(value: SpendingLimit.none, title: strings(SpendingLimitCopy.none))]
    }
}

private enum SpendingLimitCopy {
    static let title = Phrase("Spending limit per request", "Límite de gasto por pedido")
    static let hint = Phrase(
        "If a single request reaches this amount in model calls, I stop. I count what the provider tells me, or an "
            + "estimate from its prices. If I do not know what a model costs, this limit cannot stop it.",
        "Si un solo pedido llega a este monto en llamadas al modelo, paro. Cuento lo que me informa el proveedor, o "
            + "una estimación con sus precios. Si no sé cuánto cuesta un modelo, este límite no puede frenarlo.")
    static let none = Phrase("No limit", "Sin límite")
}
