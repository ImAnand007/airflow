import FreefallProtocol
import SwiftUI

/// The panel while local models download: the bar, its sizes and the controls.
struct PanelDownloading: View {
    let guide: Guide
    @Environment(\.colorScheme) private var scheme
    private var strings: Strings { guide.strings }

    var body: some View {
        let progress = guide.progress
        VStack(alignment: .leading, spacing: PanelDesign.gap) {
            PanelCard {
                Text(verbatim: progress.title).figtree(PanelDesign.quoteSize, .medium)
                    .lineHeight(PanelDesign.quoteLineHeight, size: PanelDesign.quoteSize)
                    .fixedSize(horizontal: false, vertical: true)
                PanelProgressBar(fraction: progress.fraction)
                HStack(spacing: 0) {
                    caption(progress.size)
                    Spacer(minLength: 0)
                    caption(progress.remaining)
                }
            }
            Text(strings.copy(.closeHint)).figtree(PanelDesign.labelSize)
                .lineHeight(PanelDesign.labelLineHeight, size: PanelDesign.labelSize)
                .foregroundStyle(Palette(scheme).muted)
                .fixedSize(horizontal: false, vertical: true)
            HStack(spacing: PanelDesign.buttonGap) {
                Button(strings.text(progress.action ?? .pause), action: guide.transfer)
                    .buttonStyle(SoftButton(height: PanelDesign.guideButton))
                Button(strings.copy(.tour)) { guide.showTour?() }
                    .buttonStyle(SoftButton(height: PanelDesign.guideButton))
            }
        }.frame(maxWidth: .infinity, alignment: .leading)
    }

    private func caption(_ text: String) -> some View {
        Text(verbatim: text).figtree(PanelDesign.labelSize)
            .lineHeight(PanelDesign.labelLineHeight, size: PanelDesign.labelSize)
            .foregroundStyle(Palette(scheme).muted)
    }
}

/// The thin bar that shows how much of the download is done.
struct PanelProgressBar: View {
    let fraction: Double
    @Environment(\.colorScheme) private var scheme

    var body: some View {
        GeometryReader { proxy in
            ZStack(alignment: .leading) {
                RoundedRectangle(cornerRadius: PanelDesign.barRadius)
                    .fill(Palette(scheme).shade.opacity(PanelDesign.barTrack))
                RoundedRectangle(cornerRadius: PanelDesign.barRadius)
                    .fill(Design.accent)
                    .frame(width: proxy.size.width * fraction)
            }
        }.frame(height: PanelDesign.barHeight)
    }
}
