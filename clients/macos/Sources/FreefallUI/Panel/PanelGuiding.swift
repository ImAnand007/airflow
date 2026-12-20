import FreefallProtocol
import SwiftUI

/// The panel in guide mode: the numbered steps, the promise and the two ways out.
struct PanelGuiding: View {
    let guide: Guide
    private var strings: Strings { guide.strings }

    private enum Words {
        static let note = Phrase("I touch nothing: I mark each step on the screen and say it out loud.",
                                 "No toco nada: te marco cada paso en la pantalla y lo digo en voz alta.")
        static let youDoIt = Phrase("You do it", "Hacelo vos")
    }

    var body: some View {
        VStack(alignment: .leading, spacing: PanelDesign.gap) {
            PanelModeControl(guide: guide)
            PanelStepsCard(plan: PanelPlan(guide.status))
            PanelCaption(strings(Words.note))
            HStack(spacing: PanelDesign.buttonGap) {
                Button(strings(Words.youDoIt)) { guide.setMode(.act) }
                    .buttonStyle(SoftButton(height: PanelDesign.guideButton))
                Button(strings.text(.finish), action: guide.stop)
                    .buttonStyle(SoftButton(height: PanelDesign.guideButton))
            }
        }.frame(maxWidth: .infinity, alignment: .leading)
    }
}
