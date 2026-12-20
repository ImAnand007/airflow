import SwiftUI

/// The spoken pill of the guide. Offline it holds the design's resting aura and hides the words.
struct PracticeListening: View {
    let text: String
    let strings: Strings
    let interval: Double
    @Environment(\.snapshot) private var snapshot

    var body: some View {
        if snapshot {
            still
        } else {
            moving()
        }
    }

    private var still: some View {
        Text(text).figtree(Design.TypeSize.body, .medium).opacity(0)
            .lineHeight(Design.bubbleLineHeight, size: Design.TypeSize.body)
            .padding(.leading, Design.Space.section)
            .padding(.trailing, Design.Space.inset)
            .padding(.vertical, Design.Space.compact)
            .frame(minWidth: Design.demoListeningWidth, minHeight: Design.control)
            .background { RestingAura() }
            .glass(Design.pillRadius, pill: true)
    }

    private func moving() -> some View {
        var bubble = Bubble(.listening(text), strings: strings) { _ in }
        bubble.interval = interval
        return bubble
    }
}

private struct RestingAura: View {
    var body: some View {
        GeometryReader { proxy in
            let box = CGSize(
                width: (proxy.size.width - 2 * Metrics.border) * Design.auraWidth,
                height: (proxy.size.height - 2 * Metrics.border) * Metrics.auraHeight)
            let radius = min(box.width, box.height) / 2
            Ellipse().fill(
                RadialGradient(gradient: Design.auraGradient, center: .center, startRadius: 0, endRadius: radius)
            )
            .frame(width: box.width, height: box.height).blur(radius: Design.auraBlur)
            .scaleEffect(x: Metrics.auraRest, y: 1).opacity(Metrics.auraOpacity)
            .position(x: proxy.size.width / 2, y: proxy.size.height / 2)
        }
    }
}

private enum Metrics {
    static let border: CGFloat = 1
    static let auraHeight: CGFloat = 2.3
    static let auraRest: CGFloat = 0.34
    static let auraOpacity: Double = 0.45
}
