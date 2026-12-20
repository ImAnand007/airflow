import AppKit
import SwiftUI

/// The exclusive period choices of the usage page, as the design draws them.
struct UsagePeriodStrip: View {
    let label: String
    let options: [(value: UsagePeriod, title: String)]
    let selection: UsagePeriod
    let select: (UsagePeriod) -> Void
    @Environment(\.colorScheme) private var scheme

    var body: some View {
        let palette = Palette(scheme)

        return HStack(spacing: 0) {
            ForEach(options, id: \.value) { option in
                Button { select(option.value) } label: {
                    Text(option.title).figtree(UsageMetrics.segmentSize, .medium).lineLimit(1)
                        .frame(width: advance(option.title), alignment: .leading)
                        .frame(height: UsageMetrics.segmentHeight)
                        .padding(.horizontal, UsageMetrics.segmentInset)
                        .background(palette.paper.opacity(option.value == selection ? 1 : 0),
                                    in: RoundedRectangle(cornerRadius: UsageMetrics.segmentRadius))
                        .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .accessibilityAddTraits(option.value == selection ? .isSelected : [])
            }
        }
        .padding(UsageMetrics.segmentedPadding)
        .background(palette.shade.opacity(UsageMetrics.segmentedFill),
                    in: RoundedRectangle(cornerRadius: UsageMetrics.segmentedRadius))
        .fixedSize()
        .accessibilityElement(children: .contain).accessibilityLabel(label)
    }

    /// The exact advance of a label: without it SwiftUI snaps each segment to the pixel grid and drifts.
    private func advance(_ text: String) -> CGFloat {
        let descriptor = NSFontDescriptor(fontAttributes: [
            .family: Design.family,
            .traits: [NSFontDescriptor.TraitKey.weight: NSFont.Weight.medium]
        ])
        guard let font = NSFont(descriptor: descriptor, size: UsageMetrics.segmentSize) else { return 0 }
        return NSAttributedString(string: text, attributes: [.font: font]).size().width
    }
}
