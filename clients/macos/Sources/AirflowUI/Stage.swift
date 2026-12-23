import SwiftUI

struct Stage: View {
    let guide: Guide
    @Environment(\.colorScheme) private var scheme
    @Environment(\.accessibilityReduceMotion) private var reduced
    private var palette: Palette { Palette(scheme) }
    private var strings: Strings { guide.strings }
    private var step: Int { guide.practice.step }
    private var holding: Bool { guide.practice.holding }
    private var done: Bool { guide.practice.completed.contains(step) && !holding }
    private var asksForMail: Bool { step == 3 && !done }

    /// The permission notes take the room the other steps keep for the bubble.
    private var hasNotes: Bool { step == 0 && (guide.accessibilityHint != nil || guide.needsReopening) }

    var body: some View {
        column.overlay(alignment: .bottom) { speaker.padding(.bottom, Design.Space.demo) }
            .animation(reduced ? nil : Design.rise, value: done)
    }

    private var column: some View {
        VStack(spacing: Design.Space.stage) { content }
            .padding(.top, Design.Space.demo)
            .padding(.horizontal, Design.Space.demo)
            .padding(.bottom, Design.Space.demo + (hasNotes ? 0 : Design.stageBottomInset))
            .frame(maxWidth: .infinity, maxHeight: .infinity)
    }

    @ViewBuilder private var speaker: some View {
        if asksForMail {
            PracticeQuestion(strings: strings) { guide.practice.answerMail($0 ? .trySend : .skip) }
        } else if let message {
            speakerView(message).id(step).id(done)
                .transition(reduced ? .identity : .offset(y: Design.riseOffset).combined(with: .opacity))
        }
    }

    @ViewBuilder private func speakerView(_ message: Message) -> some View {
        if case .rest(let hint) = message {
            RestingPill(hint)
        } else {
            practiceBubble(message)
        }
    }

    @ViewBuilder private var content: some View {
        switch step {
        case 0: OnboardingPermissions(guide: guide)
        case 2:
            Example(guide: guide, wiki: done, mail: false)
            HStack(spacing: Design.Space.section) {
                key
                hint.fixedSize()
            }
        case 3: Example(guide: guide, wiki: false, mail: true)
        case 5:
            ModelChoices(guide: guide)
            HStack(spacing: Design.Space.actions) {
                CloudLogo(width: Design.logoWidth)
                Text(strings.copy(.lives)).foregroundStyle(palette.muted)
            }
        default:
            key
            hint
        }
    }

    private func practiceBubble(_ message: Message) -> Bubble {
        var bubble = Bubble(message, strings: strings) { _ in }
        bubble.interval = step == 2 ? Design.demoInterval : Design.wordInterval
        return bubble
    }

    private var message: Message? {
        if holding { return .listening(strings.copy(step == 1 ? .hello : .wiki)) }
        switch step {
        case 0: return nil
        case 1: return done ? .done(strings.copy(.heard)) : .rest(strings.copy(.hint))
        case 2: return done ? .done(strings.copy(.opened)) : .rest(strings.copy(.say))
        case 3:
            if let answer = guide.practice.mailAnswer {
                return .done(strings.copy(answer == .trySend ? .sent : .skipped))
            }
            return done ? .done(strings.copy(.sent)) : nil
        case 4: return done ? .stopped(strings.copy(.stopped)) : .acting(strings.copy(.sorting), strings.copy(.count))
        default: return .rest(strings.copy(.hint))
        }
    }

    private var hint: some View {
        Text(strings.copy(holding ? .release : hintLabel)).figtree(Design.TypeSize.detail).foregroundStyle(
            palette.muted)
    }

    private var hintLabel: Copy {
        switch step {
        case 4: done ? .always : .twice
        case 2: done ? .repeatSite : .holdSay
        default: done ? .again : .hold
        }
    }

    private var key: some View {
        let shape = RoundedRectangle(cornerRadius: Design.keyRadius)
        return Text(step == 4 ? "esc" : "⌥ option").figtree(Design.TypeSize.lead, .semibold).padding(
            .horizontal, Design.Space.inset
        )
        .frame(minWidth: Design.keyWidth, minHeight: Design.keyHeight).background(
            palette.paper.opacity(Design.Alpha.key), in: shape
        )
        .overlay(shape.strokeBorder(palette.shade.opacity(Design.Alpha.halo)))
        .background(shape.fill(palette.shade.opacity(Design.Alpha.border)).offset(y: Design.keyShadowOffset))
        .background { if !done && !holding && !reduced { Invite() } }
        .gesture(
            DragGesture(minimumDistance: 0).onChanged { _ in guide.practice.hold(true) }
                .onEnded { _ in
                    if step == 4 { guide.practice.stop() } else { guide.practice.hold(false) }
                }
        ).accessibilityAddTraits(.isButton)
    }
}

private struct Invite: View {
    @State private var spread = false
    var body: some View {
        RoundedRectangle(cornerRadius: Design.keyRadius + (spread ? Design.keyInvitationSpread : 0))
            .fill(Design.accent.opacity(spread ? 0 : Design.Alpha.invitation))
            .padding(spread ? -Design.keyInvitationSpread : 0).onAppear {
                withAnimation(.easeOut(duration: Design.inviteDuration).repeatForever(autoreverses: false)) {
                    spread = true
                }
            }
    }
}
