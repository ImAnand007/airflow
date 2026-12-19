import SwiftUI

package struct Welcome: View {
    let guide: Guide
    @Environment(\.colorScheme) private var scheme
    private var palette: Palette { Palette(scheme) }
    private var strings: Strings { guide.strings }
    private var step: Int { guide.practice.step }
    @State private var choosingAccount = false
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
                Stage(guide: guide).frame(width: Design.stage).frame(maxHeight: .infinity)
                    .background(
                        palette.shade.opacity(Design.Alpha.recessed),
                        in: RoundedRectangle(cornerRadius: Design.stageRadius)
                    )
                    .padding(.leading, Design.Space.inset).padding(.top, Design.Space.top)
                VStack(alignment: .leading, spacing: 0) {
                    Brand().padding(.bottom, Design.Space.stage)
                    introduction
                    if step == 5 {
                        Button(strings.intelligence(.configure)) { choosingAccount = true }
                            .buttonStyle(Press(primary: true))
                        Text(guide.accountTitle(guide.selectedPlanner)).foregroundStyle(palette.muted)
                            .padding(.top, Design.Space.actions)
                    } else {
                        steps.padding(.top, Design.Space.actions)
                    }
                    Spacer(minLength: 0)
                    navigation
                }.padding(.horizontal, Design.Space.welcome).padding(.top, Design.Space.top)
            }
            Strip(guide: guide)
        }.frame(width: Design.welcome.width, height: Design.welcome.height).glass(Design.welcomeRadius)
        .sheet(isPresented: $choosingAccount) {
            VStack(alignment: .leading) {
                HStack {
                    Text(strings.intelligence(.account)).figtree(Design.TypeSize.tab, .semibold)
                    Spacer()
                    Button(strings.text(.finish)) { choosingAccount = false }
                }
                Planner(guide: guide)
            }.padding(Design.Space.top).frame(width: 660, height: 580)
        }
    }

    private var introduction: some View {
        VStack(alignment: .leading, spacing: Design.Space.group) {
            Text(strings.copy(titles[step])).figtree(Design.TypeSize.title, .semibold).tracking(
                Design.TypeSize.title * Design.largeTracking
            ).lineHeight(Design.headingLineHeight, size: Design.TypeSize.title)
            Text(strings.copy(descriptions[step])).figtree(Design.TypeSize.lead).lineHeight(
                Design.welcomeLineHeight, size: Design.TypeSize.lead
            ).foregroundStyle(palette.copy)
        }.fixedSize(horizontal: false, vertical: true).frame(minHeight: Design.introHeight, alignment: .topLeading)
    }

    private var steps: some View {
        VStack(alignment: .leading, spacing: Design.Space.steps) {
            ForEach(labels.indices, id: \.self) { index in
                HStack(spacing: Design.Space.inline) {
                    Circle().fill(
                        index == step
                            ? Design.accent
                            : index < step && complete(index)
                                ? palette.ink : palette.shade.opacity(Design.Alpha.pending)
                    ).frame(width: Design.stepDiameter, height: Design.stepDiameter)
                    Text(strings.copy(labels[index])).figtree(Design.TypeSize.row, index == step ? .semibold : .regular)
                        .foregroundStyle(index == step ? palette.ink : palette.muted)
                }
            }
        }
    }

    private var nextTitle: String {
        if step == 5 { return strings.text(guide.granted ? .start : .refresh) }
        return complete(step) ? strings.text(.next) : strings.copy(.skip)
    }

    private var navigation: some View {
        HStack {
            if step > 0 {
                Button(strings.text(.back)) { guide.practice.move(-1) }.figtree(Design.TypeSize.body, .medium)
                    .foregroundStyle(palette.copy)
            }
            Spacer()
            Button(nextTitle) {
                if step == 5 { guide.finishPractice() } else { guide.practice.move(1) }
            }.buttonStyle(Press(primary: complete(step)))
        }
    }
}
