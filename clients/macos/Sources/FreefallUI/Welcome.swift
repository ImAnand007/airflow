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
            FlowText(
                strings.copy(titles[step]), size: Design.TypeSize.title, weight: .semibold,
                lineHeight: Design.headingLineHeight,
                tracking: Design.TypeSize.title * Design.largeTracking)
                .foregroundStyle(palette.ink)
                .frame(maxWidth: .infinity, alignment: .leading)
            FlowText(
                strings.copy(descriptions[step]), size: Design.TypeSize.lead, weight: .regular,
                lineHeight: Design.welcomeLineHeight, tracking: Metrics.leadTracking)
                .foregroundStyle(palette.copy)
                .frame(maxWidth: .infinity, alignment: .leading)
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

private enum Metrics {
    static let border: CGFloat = 1
    static let stepRow: CGFloat = 16.5
    /// The shared paragraph view measures with kerning off, so a lead paragraph needs this much
    /// tightening to break at the same word as the browser.
    static let leadTracking: CGFloat = -0.005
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
