import FreefallProtocol
import SwiftUI

/// The panel while local models download: the bar, its sizes and the controls.
struct PanelDownloading: View {
    let guide: Guide
    private var strings: Strings { guide.strings }

    var body: some View {
        let progress = guide.progress
        VStack(alignment: .leading, spacing: PanelDesign.gap) {
            PanelCard {
                PanelQuote(progress.title)
                PanelProgressBar(fraction: progress.fraction)
                HStack(spacing: 0) {
                    PanelCaption(progress.size)
                    Spacer(minLength: 0)
                    PanelCaption(progress.remaining)
                }
            }
            PanelCaption(strings.copy(.closeHint))
            HStack(spacing: PanelDesign.buttonGap) {
                Button(strings.text(progress.action ?? .pause), action: guide.transfer)
                    .buttonStyle(SoftButton(height: PanelDesign.guideButton))
                Button(strings.copy(.tour)) { guide.showTour?() }
                    .buttonStyle(SoftButton(height: PanelDesign.guideButton))
            }
        }.frame(maxWidth: .infinity, alignment: .leading)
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
