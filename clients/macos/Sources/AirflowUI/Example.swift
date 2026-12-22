import SwiftUI

struct Example: View {
    let guide: Guide
    let wiki: Bool
    let mail: Bool
    @Environment(\.colorScheme) private var scheme
    private var strings: Strings { guide.strings }
    private var palette: Palette { Palette(scheme) }

    var body: some View {
        let shape = RoundedRectangle(cornerRadius: Design.keyRadius)
        VStack(spacing: 0) {
            addressBar
            palette.shade.opacity(Design.Alpha.divider).frame(height: Design.Space.hairline)
            page.padding(.horizontal, Design.Space.primary).padding(.vertical, Design.Space.inset)
                .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
        }
        .padding(Metrics.border)
        .frame(width: Design.stageCardWidth, height: Design.stageCardHeight)
        .background(palette.paper.opacity(Design.Alpha.example), in: shape)
        .overlay(shape.strokeBorder(palette.shade.opacity(Design.Alpha.hairline)))
        .shadow(
            color: Design.shade.opacity(Design.Alpha.hairline), radius: Design.demoShadow.radius, y: Design.demoShadow.y
        )
        .clipShape(shape)
    }

    private var addressBar: some View {
        Text(showsWiki ? (strings.spanish ? "es.wikipedia.org" : "en.wikipedia.org") : strings.copy(.blank))
            .figtree(Design.TypeSize.address).foregroundStyle(palette.muted).padding(.horizontal, Metrics.chipInset)
            .frame(height: Metrics.chipHeight).frame(maxWidth: .infinity, alignment: .leading)
            .background(palette.shade.opacity(Design.Alpha.chip), in: RoundedRectangle(cornerRadius: Metrics.chipRadius))
            .padding(.horizontal, Design.Space.group).frame(height: Metrics.barHeight)
    }

    private var showsWiki: Bool { wiki || guide.practice.completed.contains(2) }

    @ViewBuilder private var page: some View {
        VStack(alignment: .leading, spacing: Design.Space.inline) { pageContent }
    }

    @ViewBuilder private var pageContent: some View {
        if mail {
            Text(strings.copy(.recipient)).figtree(Design.TypeSize.detail).foregroundStyle(palette.muted)
            bar(0.88)
            bar(0.64)
            Spacer(minLength: 0)
            send.frame(maxWidth: .infinity, alignment: .trailing)
        } else if wiki {
            Text("Wikipedia").figtree(Design.TypeSize.example, .semibold).tracking(
                Design.TypeSize.example * Design.smallTracking)
            Text(strings.copy(.encyclopedia)).figtree(Design.TypeSize.caption).foregroundStyle(palette.muted)
                .padding(.bottom, Design.Space.compact)
            bar(0.92)
            bar(0.78)
            bar(0.86)
        } else {
            bar(0.46)
            bar(0.82)
            bar(0.70)
        }
    }

    private func bar(_ fraction: Double) -> some View {
        RoundedRectangle(cornerRadius: Metrics.lineRadius)
            .fill(palette.shade.opacity(Design.Alpha.track))
            .frame(width: Metrics.bodyWidth * fraction, height: Design.mockLineHeight)
    }

    private var send: some View {
        Text(strings.copy(.send)).figtree(Design.TypeSize.detail, .semibold).padding(
            .horizontal, Metrics.sendInset
        ).frame(height: Metrics.sendHeight)
            .overlay(
                RoundedRectangle(cornerRadius: Design.mockSendRadius).strokeBorder(
                    Design.accent, lineWidth: Design.ringWidth)
            )
            .background(
                RoundedRectangle(cornerRadius: Design.ringRadius)
                    .stroke(Design.accent.opacity(Design.Alpha.halo), lineWidth: Design.mockHalo).padding(
                        -Design.mockHalo / 2)
            )
    }
}

private enum Metrics {
    static let border: CGFloat = 1
    static let barHeight: CGFloat = 34
    static let chipHeight: CGFloat = 18
    static let chipRadius: CGFloat = 9
    static let chipInset: CGFloat = 10
    static let bodyWidth: CGFloat = 358
    static let lineRadius: CGFloat = 5
    static let sendInset: CGFloat = 15.5
    static let sendHeight: CGFloat = 35
}
