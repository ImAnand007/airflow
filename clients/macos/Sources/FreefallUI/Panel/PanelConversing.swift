import FreefallCore
import FreefallProtocol
import SwiftUI

/// The panel during a live spoken conversation: what was heard, what was said and how to end it.
struct PanelConversing: View {
    let guide: Guide
    @Environment(\.colorScheme) private var scheme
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
                caption(strings(Words.you))
                if let transcript = guide.status.transcript {
                    quote("«\(transcript.displayText)»")
                }
                caption(Design.brand)
                if let answer = guide.status.answer {
                    quote(answer.content.text)
                }
            }
            Text(strings(Words.note)).figtree(PanelDesign.labelSize)
                .lineHeight(PanelDesign.labelLineHeight, size: PanelDesign.labelSize)
                .foregroundStyle(Palette(scheme).muted)
                .fixedSize(horizontal: false, vertical: true)
            HStack(spacing: PanelDesign.actionGap) {
                Button(strings(Words.end), action: guide.stopConversation).buttonStyle(PanelPrimaryButton())
                StatusPill(vendor, tone: .accent)
            }
        }.frame(maxWidth: .infinity, alignment: .leading)
    }

    private var vendor: String {
        guide.status.settings?.conversation == .openai ? strings(Words.openAI) : strings(Words.gemini)
    }

    private func caption(_ text: String) -> some View {
        Text(verbatim: text).figtree(PanelDesign.labelSize)
            .lineHeight(PanelDesign.labelLineHeight, size: PanelDesign.labelSize)
            .foregroundStyle(Palette(scheme).muted)
    }

    private func quote(_ text: String) -> some View {
        Text(verbatim: text).figtree(PanelDesign.quoteSize, .medium)
            .lineHeight(PanelDesign.quoteLineHeight, size: PanelDesign.quoteSize)
            .fixedSize(horizontal: false, vertical: true)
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
