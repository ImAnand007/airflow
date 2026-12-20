import FreefallCore
import FreefallProtocol
import SwiftUI

/// The panel during a live spoken conversation: what was heard, what was said and how to end it.
struct PanelConversing: View {
    let guide: Guide
    private var strings: Strings { guide.strings }

    private enum Words {
        static let you = Phrase("You", "Vos")
        static let note = Phrase("Talk over me to interrupt. I listen and watch the screen while it lasts.",
                                 "Hablá encima para interrumpir. Te escucho y veo la pantalla mientras dure.")
        static let end = Phrase("End conversation", "Terminar conversación")
        static let gemini = Phrase("Gemini Live", "Gemini Live")
        static let openAI = Phrase("OpenAI Live", "OpenAI Live")
    }

    var body: some View {
        VStack(alignment: .leading, spacing: PanelDesign.gap) {
            PanelCard {
                PanelWaveform()
                PanelCaption(strings(Words.you))
                if let transcript = guide.status.transcript {
                    PanelQuote("«\(transcript.displayText)»")
                }
                PanelCaption(Design.brand)
                if let answer = guide.status.answer {
                    PanelQuote(answer.content.text)
                }
            }
            PanelCaption(strings(Words.note))
            HStack(spacing: PanelDesign.actionGap) {
                Button(strings(Words.end), action: guide.stopConversation).buttonStyle(PanelPrimaryButton())
                StatusPill(vendor, tone: .accent)
            }
        }.frame(maxWidth: .infinity, alignment: .leading)
    }

    private var vendor: String {
        guide.status.settings?.conversation == .openai ? strings(Words.openAI) : strings(Words.gemini)
    }
}

/// The ten bars the live conversation draws while it hears and speaks.
struct PanelWaveform: View {
    var body: some View {
        HStack(spacing: PanelDesign.waveGap) {
            ForEach(Array(PanelDesign.waveBars.enumerated()), id: \.offset) { _, bar in
                RoundedRectangle(cornerRadius: PanelDesign.waveRadius)
                    .fill(Design.accent.opacity(bar.opacity))
                    .frame(width: PanelDesign.waveWidth, height: bar.height)
            }
        }.frame(height: PanelDesign.waveHeight)
    }
}
