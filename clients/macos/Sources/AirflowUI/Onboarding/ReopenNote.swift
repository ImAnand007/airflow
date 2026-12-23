import SwiftUI

private enum Words {
    static let hint = Phrase("Already allowed it? macOS applies it when Airflow opens again.",
                             "¿Ya lo permitiste? macOS lo aplica cuando Airflow vuelve a abrirse.")
    static let reopen = Phrase("Reopen Airflow", "Reabrir Airflow")
}

/// Offers to open Airflow again once a permission was given that macOS applies only then.
struct ReopenNote: View {
    let guide: Guide
    @Environment(\.colorScheme) private var scheme

    @ViewBuilder var body: some View {
        if guide.needsReopening {
            HStack(spacing: Design.Space.section) {
                FlowText(guide.strings(Words.hint), size: Design.TypeSize.detail)
                    .foregroundStyle(Palette(scheme).muted)
                    .frame(maxWidth: .infinity, alignment: .leading)
                if let reopen = guide.reopen {
                    Button(guide.strings(Words.reopen), action: reopen)
                        .buttonStyle(SoftButton(height: SettingsDesign.smallButtonHeight)).fixedSize()
                }
            }
        }
    }
}
