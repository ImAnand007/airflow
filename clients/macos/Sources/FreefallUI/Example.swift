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
        VStack(alignment: .leading, spacing: 0) {
            Text(
                wiki || guide.practice.completed.contains(2)
                    ? (strings.spanish ? "es.wikipedia.org" : "en.wikipedia.org") : strings.copy(.blank)
            )
            .figtree(Design.TypeSize.address).foregroundStyle(palette.muted).padding(.horizontal, Design.Space.inline)
            .frame(height: Design.mockAddressHeight).background(palette.shade.opacity(Design.Alpha.chip), in: Capsule())
            .padding(.horizontal, Design.Space.group).frame(height: Design.mockBarHeight)
            palette.shade.opacity(Design.Alpha.divider).frame(height: 1)
            page.padding(.horizontal, Design.Space.primary).padding(.vertical, Design.Space.inset)
            Spacer(minLength: 0)
        }.frame(width: Design.stageCardWidth, height: Design.stageCardHeight).background(
            palette.paper.opacity(Design.Alpha.example), in: shape
        )
        .overlay(shape.strokeBorder(palette.shade.opacity(Design.Alpha.hairline)))
        .shadow(
            color: Design.shade.opacity(Design.Alpha.hairline), radius: Design.demoShadow.radius, y: Design.demoShadow.y
        )
    }

    private var page: some View {
        let widths = mail ? Design.exampleLines.mail : wiki ? Design.exampleLines.page : Design.exampleLines.blank
        return VStack(alignment: .leading, spacing: Design.Space.inline) {
            if mail { Text(strings.copy(.recipient)).figtree(Design.TypeSize.caption).foregroundStyle(palette.muted) }
            if wiki {
                Text("Wikipedia").figtree(Design.TypeSize.example, .semibold).tracking(
                    Design.TypeSize.example * Design.smallTracking)
                Text(strings.copy(.encyclopedia)).figtree(Design.TypeSize.caption).foregroundStyle(palette.muted)
                    .padding(.bottom, Design.Space.compact)
            }
            ForEach(widths, id: \.self) { width in
                Capsule().fill(palette.shade.opacity(Design.Alpha.track))
                    .frame(
                        width: (Design.stageCardWidth - 2 * Design.Space.primary) * width, height: Design.mockLineHeight
                    )
            }
            if mail {
                Spacer()
                Text(strings.copy(.send)).figtree(Design.TypeSize.detail, .semibold).padding(
                    .horizontal, Design.Space.section
                ).frame(height: Design.chipHeight)
                    .overlay(
                        RoundedRectangle(cornerRadius: Design.mockSendRadius).strokeBorder(
                            Design.accent, lineWidth: Design.ringWidth)
                    )
                    .background(
                        RoundedRectangle(cornerRadius: Design.ringRadius)
                            .stroke(Design.accent.opacity(Design.Alpha.halo), lineWidth: Design.mockHalo).padding(
                                -Design.mockHalo / 2)
                    )
                    .frame(maxWidth: .infinity, alignment: .trailing)
            }
        }
    }
}
