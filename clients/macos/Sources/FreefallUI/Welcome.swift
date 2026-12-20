import SwiftUI

package struct Welcome: View {
    let guide: Guide
    @Environment(\.colorScheme) private var scheme
    private var palette: Palette { Palette(scheme) }
    private var strings: Strings { guide.strings }
    private var step: Int { guide.practice.step }
    private let labels: [Copy] = [.permissions, .talk, .watch, .asks, .stop, .ready]
    private let titles: [Copy] = [.title0, .title1, .title2, .title3, .title4, .ready]
    private let descriptions: [Copy] = [.intro0, .intro1, .intro2, .intro3, .intro4, .intro5]

    package init(_ guide: Guide) { self.guide = guide }

    private func complete(_ index: Int) -> Bool {
        index == 0 ? guide.granted : guide.practice.completed.contains(index)
    }

    package var body: some View {
        VStack(spacing: 0) {
            HStack(spacing: 0) {
                Stage(guide: guide)
                    .frame(width: Design.stage)
                    .frame(maxHeight: .infinity)
                    .background(
                        palette.shade.opacity(Design.Alpha.recessed),
                        in: RoundedRectangle(cornerRadius: Design.stageRadius)
                    )
                    .padding(.leading, Design.Space.inset)
                    .padding(.top, Design.Space.inset)
                panel
            }
            Strip(guide: guide)
        }
        .padding(Metrics.border)
        .frame(width: Design.welcome.width, height: Design.welcome.height)
        .glass(Design.welcomeRadius)
    }

    private var panel: some View {
        VStack(alignment: .leading, spacing: 0) {
            Brand().padding(.bottom, Design.Space.stage)
            introduction
            steps.padding(.top, Design.Space.actions)
            Spacer(minLength: 0)
            navigation
        }
        .padding(.horizontal, Design.Space.welcome)
        .padding(.top, Design.Space.top)
    }

    private var introduction: some View {
        VStack(alignment: .leading, spacing: Design.Space.group) {
            OnboardingParagraph(
                strings.copy(titles[step]), size: Design.TypeSize.title, weight: .semibold,
                tracking: Design.TypeSize.title * Design.largeTracking,
                lineHeight: Design.TypeSize.title * Design.headingLineHeight, lift: Metrics.titleLift,
                color: palette.ink)
            OnboardingParagraph(
                strings.copy(descriptions[step]), size: Design.TypeSize.lead, weight: .regular,
                tracking: Design.TypeSize.lead * Metrics.leadTracking, lineHeight: Design.TypeSize.lead * Design.welcomeLineHeight,
                lift: Metrics.leadLift, color: palette.copy)
        }.fixedSize(horizontal: false, vertical: true).frame(minHeight: Design.introHeight, alignment: .topLeading)
    }

    private var steps: some View {
        VStack(alignment: .leading, spacing: Design.Space.steps) {
            ForEach(labels.indices, id: \.self) { index in
                HStack(spacing: Design.Space.inline) {
                    Circle().fill(marker(index)).frame(width: Design.stepDiameter, height: Design.stepDiameter)
                    Text(strings.copy(labels[index])).figtree(Design.TypeSize.row, index == step ? .semibold : .regular)
                        .foregroundStyle(index == step ? palette.ink : palette.muted)
                }.frame(height: Metrics.stepRow)
            }
        }
    }

    private func marker(_ index: Int) -> Color {
        if index == step { return Design.accent }
        return index < step && complete(index) ? palette.ink : palette.shade.opacity(Design.Alpha.pending)
    }

    private var navigation: some View {
        HStack(spacing: 0) {
            Button(action: { guide.practice.move(-1) }) {
                Text(strings.text(.back)).figtree(Design.TypeSize.body, .medium).foregroundStyle(palette.copy)
                    .padding(.horizontal, Design.Space.group).frame(height: Design.control)
            }
            .buttonStyle(.plain)
            .offset(x: -Design.Space.group)
            .opacity(step == 0 ? 0 : 1)
            .disabled(step == 0)
            .accessibilityHidden(step == 0)
            Spacer(minLength: 0)
            Button(nextTitle, action: advance).buttonStyle(NextPress(primary: step == 5 || complete(step)))
        }
    }

    private var nextTitle: String {
        step == 5 ? strings.text(.start) : complete(step) ? strings.text(.next) : strings.copy(.skip)
    }

    private func advance() {
        if step == 5 { guide.finishPractice() } else { guide.practice.move(1) }
    }
}

/// A paragraph that is broken into lines of an exact height, so the spacing matches the design.
struct OnboardingParagraph: View {
    let text: String
    let size: CGFloat
    let weight: Font.Weight
    let tracking: CGFloat
    let lineHeight: CGFloat
    let lift: CGFloat
    var color: Color?
    var alignment: HorizontalAlignment = .leading

    init(_ text: String, size: CGFloat, weight: Font.Weight, tracking: CGFloat,
         lineHeight: CGFloat, lift: CGFloat, color: Color? = nil, alignment: HorizontalAlignment = .leading) {
        self.text = text
        self.size = size
        self.weight = weight
        self.tracking = tracking
        self.lineHeight = lineHeight
        self.lift = lift
        self.color = color
        self.alignment = alignment
    }

    var body: some View {
        let words = text.split(separator: " ").map(String.init)
        OnboardingParagraphLayout(lineHeight: lineHeight, lift: lift, centred: alignment == .center) {
            line(" ")
            ForEach(words.indices, id: \.self) { index in
                line(words[index])
            }
        }.accessibilityElement(children: .ignore).accessibilityLabel(text)
    }

    private func line(_ word: String) -> some View {
        Text(word).figtree(size, weight).tracking(tracking).foregroundStyle(color ?? Design.ink)
    }
}

private struct OnboardingParagraphLayout: Layout {
    let lineHeight: CGFloat
    let lift: CGFloat
    let centred: Bool

    func sizeThatFits(proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) -> CGSize {
        let width = proposal.width ?? 0
        return CGSize(width: width, height: CGFloat(rows(subviews, width: width).count) * lineHeight)
    }

    func placeSubviews(in bounds: CGRect, proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) {
        let gap = subviews[0].sizeThatFits(.unspecified).width
        for (index, row) in rows(subviews, width: bounds.width).enumerated() {
            let rowWidth = row.reduce(0) { $0 + $1.sizeThatFits(.unspecified).width } + gap * CGFloat(row.count - 1)
            var x = centred ? bounds.midX - rowWidth / 2 : bounds.minX
            let y = bounds.minY + CGFloat(index) * lineHeight - lift
            for word in row {
                word.place(at: CGPoint(x: x, y: y), anchor: .topLeading, proposal: .unspecified)
                x += word.sizeThatFits(.unspecified).width + gap
            }
        }
    }

    private func rows(_ subviews: Subviews, width: CGFloat) -> [[LayoutSubview]] {
        let gap = subviews[0].sizeThatFits(.unspecified).width
        var result: [[LayoutSubview]] = []
        var row: [LayoutSubview] = []
        var used: CGFloat = 0
        for index in 1..<subviews.count {
            let word = subviews[index]
            let wordWidth = word.sizeThatFits(.unspecified).width
            if !row.isEmpty && used + gap + wordWidth > width {
                result.append(row)
                row = []
                used = 0
            }
            used += (row.isEmpty ? 0 : gap) + wordWidth
            row.append(word)
        }
        if !row.isEmpty { result.append(row) }
        return result
    }
}

private enum Metrics {
    static let border: CGFloat = 1
    static let stepRow: CGFloat = 16.5
    static let titleLift: CGFloat = 1.5
    static let leadLift: CGFloat = -2.5
    static let leadTracking: CGFloat = -0.006
}

private struct NextPress: ButtonStyle {
    var primary = false
    @Environment(\.colorScheme) private var scheme

    func makeBody(configuration: Configuration) -> some View {
        let palette = Palette(scheme)
        let shape = RoundedRectangle(cornerRadius: Design.buttonRadius)
        return configuration.label
            .figtree(Design.TypeSize.body, .semibold)
            .padding(.horizontal, Design.Space.primary + Metrics.border)
            .frame(height: Design.control)
            .foregroundStyle(primary ? palette.paper : palette.ink)
            .background(primary ? palette.ink : palette.paper.opacity(Design.Alpha.button), in: shape)
            .overlay(shape.strokeBorder(palette.shade.opacity(primary ? 0 : Design.Alpha.border)))
            .opacity(configuration.isPressed ? 0.7 : 1)
    }
}
