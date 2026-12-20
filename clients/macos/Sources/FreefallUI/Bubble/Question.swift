import SwiftUI

/// The bubble that asks before an action that sends, deletes or pays.
struct BubbleQuestion: View {
    let title: String
    let detail: String
    let strings: Strings
    let compact: Bool
    let practice: Bool
    let reply: (Bool) -> Void
    @Environment(\.colorScheme) private var scheme

    private var palette: Palette { Palette(scheme) }

    var body: some View {
        let small = compact || practice
        let width: CGFloat =
            compact ? Design.bubbleWidth : practice ? Design.practiceQuestionWidth : Design.questionWidth
        let inset = small ? Design.Space.section : Design.Space.control
        let button = (width - 2 * inset - Design.Space.actions) / 2

        return VStack(alignment: .leading, spacing: Design.Space.inline) {
            Text(verbatim: title).figtree(compact ? Design.TypeSize.body : Design.TypeSize.lead, .semibold)
                .fixedSize(horizontal: false, vertical: true)
            if !detail.isEmpty { Text(detail).figtree(Design.TypeSize.detail).foregroundStyle(palette.muted) }
            HStack(spacing: Design.Space.actions) {
                Button(strings.text(.yes)) { reply(true) }.buttonStyle(Press(primary: true, width: button))
                Button(strings.text(.no)) { reply(false) }.buttonStyle(Press(width: button))
            }
        }.padding([.top, .horizontal], inset).padding(.bottom, small ? Design.Space.group : Design.Space.section)
            .frame(width: width, alignment: .leading)
            .glass(small ? Design.panelRadius : Design.pillRadius, pill: true)
    }
}
