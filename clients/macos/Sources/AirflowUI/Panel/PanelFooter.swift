import SwiftUI

/// The row that closes the panel: settings, how it works and quit.
struct PanelFooter: View {
    let strings: Strings
    let settings: () -> Void
    let setup: () -> Void
    let quit: () -> Void
    @Environment(\.colorScheme) private var scheme

    private enum Words {
        static let settings = Phrase("Settings…", "Ajustes…")
    }

    var body: some View {
        VStack(spacing: 0) {
            Palette(scheme).shade.opacity(PanelDesign.divider).frame(height: 1)
            HStack(spacing: 0) {
                button(strings(Words.settings), settings)
                Spacer(minLength: 0)
                button(strings.text(.setup), setup)
                Spacer(minLength: 0)
                button(strings.text(.quit), quit)
            }.padding(.top, PanelDesign.buttonGap)
        }.padding(.top, PanelDesign.footerTop)
    }

    private func button(_ title: String, _ action: @escaping () -> Void) -> some View {
        Button(action: action) {
            Text(title).figtree(PanelDesign.footerSize)
                .padding(.horizontal, PanelDesign.footerInset).frame(height: PanelDesign.footerHeight)
                .contentShape(Rectangle())
        }.buttonStyle(.plain)
    }
}
