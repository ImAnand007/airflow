import SwiftUI

struct Aura: View {
    @Environment(\.snapshot) private var snapshot
    @Environment(\.accessibilityReduceMotion) private var reduced
    @State private var origin = Date()
    var level: Double?

    nonisolated static func level(_ phase: Double) -> (scale: Double, opacity: Double) {
        let frames = Design.levels
        let index = frames.firstIndex { $0.time >= phase } ?? frames.count - 1
        guard index > 0 else { return (frames[0].scale, frames[0].opacity) }

        let first = frames[index - 1]
        let last = frames[index]
        let progress = min(1, (phase - first.time) / (last.time - first.time))
        let eased = UnitCurve.easeInOut.value(at: progress)
        return (
            first.scale + (last.scale - first.scale) * eased,
            first.opacity + (last.opacity - first.opacity) * eased
        )
    }

    var body: some View {
        if snapshot {
            let start = Design.levels[0]
            ellipse.scaleEffect(x: start.scale, y: 1).opacity(start.opacity)
        } else if reduced {
            ellipse
        } else if let level {
            let amount = 0.35 + 0.85 * min(1, max(0, level))
            ellipse.scaleEffect(x: amount, y: 1).opacity(0.45 + 0.5 * min(1, max(0, level)))
                .animation(.easeOut(duration: 0.16), value: level)
        } else {
            TimelineView(.animation) { clock in
                let cycle = clock.date.timeIntervalSince(origin) / Design.speakDuration
                let level = Self.level(cycle - floor(cycle))
                ellipse.scaleEffect(x: level.scale, y: 1).opacity(level.opacity)
            }
        }
    }

    private var ellipse: some View {
        GeometryReader { proxy in
            let width = proxy.size.width * Design.auraWidth
            let height = proxy.size.height * Design.auraHeight
            Ellipse().fill(
                RadialGradient(gradient: Design.auraGradient, center: .center, startRadius: 0, endRadius: height / 2)
            )
            .frame(width: height, height: height).scaleEffect(x: width / max(1, height), y: 1)
            .blur(radius: Design.auraBlur).position(x: proxy.size.width / 2, y: proxy.size.height / 2)
        }
    }
}

struct SpokenWord: Identifiable, Equatable {
    let id: Int
    let text: String

    static func split(_ transcript: String) -> [Self] {
        transcript.split(whereSeparator: \.isWhitespace).enumerated().map {
            Self(id: $0.offset, text: String($0.element))
        }
    }

    func delay(after count: Int, interval: Double) -> Double? {
        guard id >= count else { return nil }
        return Double(id - count) * interval
    }
}

struct Speech: View {
    let text: String
    let interval: Double
    @Environment(\.snapshot) private var snapshot
    @State private var shown = 0

    var body: some View {
        if snapshot {
            FlowText(text, size: Design.TypeSize.body, weight: .medium, lineHeight: Design.bubbleLineHeight)
                .accessibilityElement(children: .ignore).accessibilityLabel(text)
        } else {
            animated
        }
    }

    private var animated: some View {
        let words = SpokenWord.split(text)
        return WordLines {
            ForEach(words.suffix(32)) { word in
                RisingWord(text: word.text, delay: word.delay(after: shown, interval: interval))
            }
        }.figtree(Design.TypeSize.body, .medium).accessibilityElement(children: .combine)
            .onChange(of: words.count, initial: true) { _, count in shown = max(shown, count) }
    }
}

private struct WordLines: Layout {
    private let gap: CGFloat = Design.wordSpace

    func sizeThatFits(proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) -> CGSize {
        let width = min(proposal.width ?? Design.maxSpeechWidth, Design.maxSpeechWidth)
        let rows = lines(subviews, width: width)
        return CGSize(width: rows.map(\.width).max() ?? 0, height: CGFloat(rows.count) * Design.speechLineHeight)
    }

    func placeSubviews(in bounds: CGRect, proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) {
        for (index, row) in lines(subviews, width: bounds.width).enumerated() {
            var x = bounds.midX - row.width / 2
            let y = bounds.minY + (CGFloat(index) + 0.5) * Design.speechLineHeight
            for word in row.words {
                word.place(at: CGPoint(x: x, y: y), anchor: .leading, proposal: .unspecified)
                x += word.sizeThatFits(.unspecified).width + gap
            }
        }
    }

    private func lines(_ subviews: Subviews, width: CGFloat) -> [(words: [LayoutSubview], width: CGFloat)] {
        var rows: [([LayoutSubview], CGFloat)] = []
        var words: [LayoutSubview] = []
        var used: CGFloat = 0
        for word in subviews {
            let size = word.sizeThatFits(.unspecified).width
            if !words.isEmpty && used + gap + size > width {
                rows.append((words, used))
                words = []
                used = 0
            }
            used += (words.isEmpty ? 0 : gap) + size
            words.append(word)
        }
        if !words.isEmpty { rows.append((words, used)) }
        return rows
    }
}

private struct RisingWord: View {
    @Environment(\.snapshot) private var snapshot
    let text: String
    let delay: Double?
    @Environment(\.accessibilityReduceMotion) private var reduced
    @State private var appeared = false

    var body: some View {
        let visible = reduced || snapshot || appeared
        Text(verbatim: text).lineLimit(1).frame(maxWidth: Design.maxSpeechWidth).opacity(visible ? 1 : 0)
            .offset(y: visible ? 0 : Design.wordLift).blur(radius: visible ? 0 : Design.wordBlur)
            .onAppear {
                guard let delay, !reduced else {
                    appeared = true
                    return
                }
                withAnimation(Design.wordCurve.delay(delay)) { appeared = true }
            }
    }
}
