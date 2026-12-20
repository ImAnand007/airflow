import FreefallProtocol
import SwiftUI

/// The line that says whether the window is seen and the work continues in the background.
struct PanelWatchLine: View {
    let guide: Guide
    @Environment(\.colorScheme) private var scheme

    private enum Words {
        static let watching = Phrase("Seeing the window", "Viendo la ventana")
        static let notWatching = Phrase("Without seeing the screen", "Sin ver la pantalla")
        static let inBackground = Phrase("in the background", "en segundo plano")
    }

    var body: some View {
        HStack(spacing: PanelDesign.stepGap) {
            IconView(.eye, size: PanelDesign.eyeSize, weight: PanelDesign.eyeWeight, color: Palette(scheme).muted)
            Text(verbatim: line).figtree(PanelDesign.labelSize)
                .lineHeight(PanelDesign.labelLineHeight, size: PanelDesign.labelSize)
                .foregroundStyle(Palette(scheme).muted)
        }
    }

    private var line: String {
        let strings = guide.strings
        var parts = [strings(guide.status.settings?.look == true ? Words.watching : Words.notWatching)]
        if guide.status.settings?.background == true { parts.append(strings(Words.inBackground)) }
        return parts.joined(separator: " · ")
    }
}
