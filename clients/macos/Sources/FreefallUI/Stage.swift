import SwiftUI

struct Stage: View {
    let guide: Guide
    @Environment(\.colorScheme) private var scheme
    @Environment(\.accessibilityReduceMotion) private var reduced
    @Environment(\.snapshot) private var snapshot
    private var palette: Palette { Palette(scheme) }
    private var strings: Strings { guide.strings }
    private var step: Int { guide.practice.step }
    private var holding: Bool { guide.practice.holding }
    private var done: Bool { guide.practice.completed.contains(step) && !holding }
    private var clip: OnboardingClip? { OnboardingClip.forStep(step) }
    private var clipVideo: URL? { clip.flatMap { guide.clips.video(for: $0, spanish: strings.spanish) } }
    private var clipFrame: URL? { clip.flatMap { guide.clips.frame(for: $0) } }
    private var hasClip: Bool { clipVideo != nil }
    private var showsClip: Bool {
        guide.practice.showsClip(for: step, reduceMotion: reduced, hasClip: hasClip)
    }

    var body: some View {
        ZStack {
            liveStage
            if showsClip {
                clipLayer.transition(.opacity)
                controls.transition(.identity)
            }
        }
        .animation(reduced ? nil : Design.clipFade, value: showsClip)
        .task(id: step) { logMissingClip() }
    }

    private var liveStage: some View {
        stage(controlsOnly: false)
            .overlay(alignment: .bottom) {
                if let message {
                    practiceBubble(message).id(done).id(step).padding(.bottom, Design.Space.demo)
                        .transition(reduced ? .identity : .offset(y: Design.riseOffset).combined(with: .opacity))
                }
            }.animation(reduced ? nil : Design.rise, value: done)
    }

    private var controls: some View {
        stage(controlsOnly: true)
            .overlay(alignment: .bottom) {
                if step == 3, let message {
                    practiceBubble(message).padding(.bottom, Design.Space.demo)
                }
            }.allowsHitTesting(false)
    }

    private var clipLayer: some View {
        Group {
            if snapshot {
                if let clipFrame { ClipFrame(url: clipFrame) } else { Color.clear }
            } else if let clipVideo {
                ClipLayer(url: clipVideo).id(step)
            } else {
                Color.clear
            }
        }.frame(maxWidth: .infinity, maxHeight: .infinity)
            .clipShape(RoundedRectangle(cornerRadius: Design.stageRadius))
            .allowsHitTesting(false)
    }

    private func stage(controlsOnly: Bool) -> some View {
        VStack(spacing: Design.Space.stage) {
            switch step {
            case 0: permissions
            case 2:
                Example(guide: guide, wiki: done, mail: false).opacity(controlsOnly ? 0 : 1)
                HStack(spacing: Design.Space.section) {
                    key
                    hint.frame(maxWidth: Design.hintWidth, alignment: .leading).opacity(controlsOnly ? 0 : 1)
                }
            case 3: Example(guide: guide, wiki: false, mail: true).opacity(controlsOnly ? 0 : 1)
            case 5:
                VStack(spacing: Design.Space.inset) {
                    Logo(Design.welcomeLogo)
                    Text(strings.copy(.lives)).foregroundStyle(palette.muted)
                }.opacity(controlsOnly ? 0 : 1)
            default:
                key
                hint.opacity(controlsOnly ? 0 : 1)
            }
        }.padding(Design.Space.demo).padding(.bottom, Design.stageBottomInset).frame(
            maxWidth: .infinity, maxHeight: .infinity
        )
    }

    private func logMissingClip() {
        guard let clip, clipVideo == nil, !snapshot else { return }
        onboardingClipLog.notice(
            "onboarding clip \(clip.rawValue, privacy: .public) is missing; live stage")
    }

    private func practiceBubble(_ message: Message) -> Bubble {
        var bubble = Bubble(message, strings: strings) { accepted in
            guide.practice.accepted = accepted
            guide.practice.completed.insert(3)
        }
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
            if done { return .done(strings.copy(guide.practice.accepted ? .sent : .refused)) }
            return .question(strings.copy(.question), strings.copy(.emailButton))
        case 4: return done ? .done(strings.copy(.stopped)) : .acting(strings.copy(.sorting), strings.copy(.count))
        default: return .rest(strings.copy(.hint))
        }
    }

    private var hint: some View {
        let label: Copy =
            switch step {
            case 4: done ? .always : .twice
            case 2: done ? .repeatSite : .holdSay
            default: done ? .again : .hold
            }
        return Text(strings.copy(holding ? .release : label)).figtree(Design.TypeSize.detail).foregroundStyle(
            palette.muted)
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

    private var permissions: some View {
        VStack(spacing: Design.Space.group) {
            permission(.microphone)
            permission(.accessibility)
            permission(.inputMonitoring)
        }.frame(width: Design.stageCardWidth)
    }

    @ViewBuilder private func permission(_ kind: PermissionKind) -> some View {
        switch kind {
        case .microphone:
            StagePermissionRow(
                permission: Permission(
                    kind: .microphone, granted: guide.microphone,
                    needsSettings: guide.microphoneNeedsSettings),
                strings: strings) { guide.request(.microphone) }
        case .accessibility:
            StagePermissionRow(
                permission: Permission(kind: .accessibility, granted: guide.accessibility,
                                       needsSettings: false),
                strings: strings) { guide.request(.accessibility) }
        case .inputMonitoring:
            InputMonitoringRow(granted: guide.inputMonitoring, strings: strings) {
                guide.request(.inputMonitoring)
            }
        }
    }
}

private struct StagePermissionRow: View {
    let permission: Permission
    let strings: Strings
    let action: () -> Void
    @Environment(\.colorScheme) private var scheme
    private var palette: Palette { Palette(scheme) }

    var body: some View {
        let shape = RoundedRectangle(cornerRadius: Design.keyRadius)
        let labels = permission.accessibility(in: strings)
        return HStack(spacing: Design.Space.section) {
            glyph.foregroundStyle(palette.muted)
            VStack(alignment: .leading, spacing: Design.Space.caption) {
                Text(strings.text(name)).figtree(Design.TypeSize.permission, .semibold)
                Text(strings.copy(purpose)).figtree(Design.TypeSize.detail).foregroundStyle(palette.muted)
                if permission.needsSettings {
                    Text(strings.copy(.microphoneSettingsHint)).figtree(Design.TypeSize.caption).foregroundStyle(
                        palette.muted)
                }
            }.frame(maxWidth: .infinity, alignment: .leading)
            if permission.granted {
                Text(strings.text(.granted)).figtree(Design.TypeSize.detail, .semibold).foregroundStyle(palette.success)
                    .accessibilityLabel(labels.label).accessibilityValue(labels.value)
                    .accessibilityIdentifier(labels.identifier)
            } else {
                Button(permission.needsSettings ? strings.copy(.openSettings) : strings.text(.allow), action: action)
                    .buttonStyle(Press()).fixedSize().accessibilityLabel(labels.label).accessibilityValue(labels.value)
                    .accessibilityIdentifier(labels.identifier)
            }
        }.padding(.horizontal, Design.Space.inset).padding(.vertical, Design.Space.control).background(
            palette.paper.opacity(Design.Alpha.field), in: shape
        )
        .overlay(shape.strokeBorder(palette.shade.opacity(Design.Alpha.hairline)))
    }

    private var glyph: Glyph { permission.kind == .microphone ? Glyph.microphone : Glyph.pointer }
    private var name: Strings.Label { permission.kind == .microphone ? .microphone : .accessibility }
    private var purpose: Copy { permission.kind == .microphone ? .microphone : .access }
}

struct InputMonitoringRow: View {
    let granted: Bool
    let strings: Strings
    let action: () -> Void
    @Environment(\.colorScheme) private var scheme
    private var palette: Palette { Palette(scheme) }

    var body: some View {
        let shape = RoundedRectangle(cornerRadius: Design.keyRadius)
        let labels = Permission(kind: .inputMonitoring, granted: granted, needsSettings: false).accessibility(
            in: strings)
        return HStack(spacing: Design.Space.section) {
            Image(systemName: "keyboard").font(.system(size: Design.iconSize)).foregroundStyle(palette.muted)
                .frame(width: Design.iconSize, height: Design.iconSize).accessibilityHidden(true)
            VStack(alignment: .leading, spacing: Design.Space.caption) {
                Text(strings.text(.inputMonitoring)).figtree(Design.TypeSize.permission, .semibold)
                Text(strings.text(.inputMonitoringPurpose)).figtree(Design.TypeSize.detail).foregroundStyle(
                    palette.muted)
            }.frame(maxWidth: .infinity, alignment: .leading)
            if granted {
                Text(strings.text(.granted)).figtree(Design.TypeSize.detail, .semibold).foregroundStyle(palette.success)
                    .accessibilityLabel(labels.label).accessibilityValue(labels.value)
                    .accessibilityIdentifier(labels.identifier)
            } else {
                Button(strings.text(.allow), action: action).buttonStyle(Press()).fixedSize()
                    .accessibilityLabel(labels.label).accessibilityValue(labels.value)
                    .accessibilityIdentifier(labels.identifier)
            }
        }.padding(.horizontal, Design.Space.inset).padding(.vertical, Design.Space.control).background(
            palette.paper.opacity(Design.Alpha.field), in: shape
        )
        .overlay(shape.strokeBorder(palette.shade.opacity(Design.Alpha.hairline)))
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
