import SwiftUI

/// The numbered disc a guide step shows.
struct StepDisc: View {
    let step: Int

    init(_ step: Int) { self.step = step }

    var body: some View {
        Text(verbatim: "\(step)")
            .figtree(Metrics.font, .semibold)
            .foregroundStyle(.white)
            .frame(width: Metrics.side, height: Metrics.side)
            .background(Design.accent, in: Circle())
            .accessibilityHidden(true)
    }
}

/// The six bars that stand for a live conversation hearing the person.
struct SpeakingBars: View {
    var body: some View {
        HStack(alignment: .center, spacing: Metrics.gap) {
            ForEach(Metrics.heights.indices, id: \.self) { index in
                RoundedRectangle(cornerRadius: Metrics.radius)
                    .fill(Design.accent)
                    .frame(width: Metrics.width, height: Metrics.heights[index])
            }
        }.frame(height: Metrics.height)
            .accessibilityHidden(true)
    }
}

private enum Metrics {
    static let side: CGFloat = 20
    static let font: CGFloat = 12
    static let width: CGFloat = 3
    static let radius: CGFloat = 2
    static let gap: CGFloat = 3
    static let height: CGFloat = 22
    static let heights: [CGFloat] = [7, 14, 20, 11, 17, 8]
}
