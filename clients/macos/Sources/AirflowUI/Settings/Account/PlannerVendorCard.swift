import SwiftUI

private enum Words {
    static let planner = Phrase("Planner", "Planificador")
    static let model = Phrase("Model", "Modelo")
    static let modelHint = Phrase("Change the model in Providers.", "Cambiá el modelo en Proveedores.")
    static let change = Phrase("Change", "Cambiar")
}

/// The planner card for a vendor account: its model, with no priority or routing controls.
struct PlannerVendorCard: View {
    let strings: Strings
    let model: String
    let change: () -> Void

    var body: some View {
        SettingsSection(strings(Words.planner)) {
            SettingsCard {
                SettingsRow(strings(Words.model), hint: strings(Words.modelHint), last: true) {
                    HStack(spacing: SettingsDesign.rowGap) {
                        Text(model).figtree(SettingsDesign.rowTitle, .medium).lineLimit(2)
                        Button(strings(Words.change), action: change).buttonStyle(SoftButton())
                    }
                }
            }
        }
    }
}
