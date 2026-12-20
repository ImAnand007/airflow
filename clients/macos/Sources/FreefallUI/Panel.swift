import FreefallCore
import FreefallProtocol
import SwiftUI

package enum PanelState: Equatable {
    case resting, working, downloading

    package init(_ status: CoreStatus, downloading: Bool) {
        if status.working || status.pending != nil {
            self = .working
        } else if downloading || !status.downloads.isEmpty {
            self = .downloading
        } else {
            self = .resting
        }
    }
}

package struct Panel: View {
    let guide: Guide
    @Environment(\.colorScheme) private var scheme
    @Environment(\.accessibilityReduceMotion) private var reduced
    private var strings: Strings { guide.strings }
    private var palette: Palette { Palette(scheme) }
    private var status: CoreStatus { guide.status }
    private var state: PanelState { PanelState(status, downloading: guide.progress.action != nil) }

    package init(_ guide: Guide) { self.guide = guide }

    package var body: some View {
        VStack(alignment: .leading, spacing: Design.Space.actions) {
            missingPermissions
            MenuWarning(guide: guide)
            header
            switch state {
            case .working: work
            case .downloading: download
            case .resting: if let transcript = status.transcript { history(transcript) }
            }
            if let settings = status.settings, state != .downloading {
                divider
                VStack(spacing: 0) {
                    row(.language, strings.name(settings.language), page: .general)
                    row(.planner, guide.accountTitle(guide.selectedPlanner), page: .account)
                    row(.activation, strings.name(settings.activation), page: .general,
                        detail: strings.activationDetail(settings))
                    MenuModeRow(guide: guide)
                    if guide.isConversing { MenuConversationRow(guide: guide) }
                }
                divider
                switches(settings)
            }
            divider
            footer
        }.padding(.horizontal, Design.Space.inset).padding(.top, Design.Space.control).padding(
            .bottom, Design.Space.section
        )
        .frame(width: Design.panel).glass(Design.panelRadius)
    }

    private var model: MenuModel { MenuModel(status, strings: strings) }

    private var requests: [Permission] { guide.missingPermissions }

    @ViewBuilder private var missingPermissions: some View {
        if !requests.isEmpty {
            VStack(alignment: .leading, spacing: Design.Space.actions) {
                ForEach(requests.indices, id: \.self) { index in
                    permissionRow(requests[index])
                }
                Text(guide.permissionRelaunchHint).figtree(Design.TypeSize.caption).foregroundStyle(palette.muted)
            }
        }
    }

    @ViewBuilder private func permissionRow(_ permission: Permission) -> some View {
        switch permission.kind {
        case .inputMonitoring:
            InputMonitoringRow(granted: permission.granted, strings: strings) {
                guide.request(permission.kind)
            }
        case .microphone, .accessibility:
            PermissionRow(permission: permission, strings: strings) { guide.request(permission.kind) }
        }
    }

    private var statusLine: String {
        if state == .downloading { return guide.progress.title }
        if let failure = guide.failure { return strings.text(failure) }
        if !guide.granted && (status.state == .stopped || status.state == .idle) { return strings.text(.refresh) }
        if let error = status.error { return error.message }
        if state == .working, let action = status.action, let place = workingPlace(action) { return place }
        if status.state == .idle { return strings.text(.idle) }
        return model.line
    }

    private func workingPlace(_ action: Action) -> String? {
        let progress = strings.progressLine(action)
        guard !progress.isEmpty else { return nil }
        return (action.app ?? status.backgroundApp).map { "\($0) · \(progress)" } ?? progress
    }

    private var header: some View {
        HStack(spacing: Design.Space.inline) {
            if state == .downloading {
                CloudMark().fill(palette.ink.opacity(Design.Alpha.dimmed))
                    .frame(width: Design.menuLogo, height: (Design.menuLogo * Design.logoRatio).rounded())
            } else {
                Logo(Design.menuLogo)
            }
            VStack(alignment: .leading, spacing: Design.Space.hairline) {
                Text(Design.brand).figtree(Design.TypeSize.lead, .semibold).tracking(
                    Design.TypeSize.lead * Design.smallTracking)
                Text(verbatim: statusLine).figtree(Design.TypeSize.caption).foregroundStyle(palette.muted)
            }
            Spacer(minLength: 0)
            if state == .resting && status.isReady && !guide.visible {
                let on = status.state != .stopped
                Button(action: guide.toggle) {
                    Capsule().fill(on ? palette.ink : palette.shade.opacity(Design.Alpha.off)).frame(
                        width: Design.toggleSize.width, height: Design.toggleSize.height
                    )
                    .overlay(alignment: on ? .trailing : .leading) {
                        Circle().fill(on && palette.dark ? palette.paper : .white).frame(
                            width: Design.thumbDiameter, height: Design.thumbDiameter
                        )
                        .shadow(
                            color: Design.shade.opacity(Design.Alpha.thumb), radius: Design.thumbShadow.radius,
                            y: Design.thumbShadow.y
                        ).padding(Design.Space.caption)
                    }.frame(width: Design.control, height: Design.control).animation(
                        makeToggleAnimation(reduceMotion: reduced), value: on
                    )
                }.accessibilityLabel(strings.text(on ? .stop : .start))
            }
        }
    }

    private var outcome: String {
        if let error = status.error { return error.message }
        if status.state == .stopped { return strings.text(.stopped) }
        if let step = status.action, !step.succeeded { return step.status }
        if let elapsed = status.elapsed {
            let seconds = Double(elapsed / .milliseconds(1)) / 1000
            let duration = seconds.formatted(
                .number.locale(Locale(identifier: strings.spanish ? "es_AR" : "en")).precision(.fractionLength(1)))
            return "\(strings.copy(.finished)) \(duration) s"
        }
        return status.answer?.content.text ?? strings.text(.idle)
    }

    private func history(_ transcript: Transcript) -> some View {
        let text = transcript.displayText

        return card(Design.Space.compact) {
            Text(strings.copy(.last)).figtree(Design.TypeSize.eyebrow, .semibold).foregroundStyle(palette.muted)
            Text(verbatim: "«\(text)»").lineLimit(3)
            HStack {
                Text(verbatim: outcome).figtree(Design.TypeSize.caption).foregroundStyle(palette.muted)
                Spacer()
                if status.isReady && !guide.visible && transcript.canRepeat {
                    Button(strings.copy(.repeatOrder), action: guide.repeatLast).figtree(
                        Design.TypeSize.caption, .semibold)
                }
            }
        }
    }

    private var work: some View {
        card(Design.Space.brand) {
            if let transcript = status.transcript {
                Text(verbatim: "«\(transcript.displayText)»").lineLimit(3)
            }
            ForEach(Array(status.steps.indices.suffix(5)), id: \.self) { index in
                let step = status.steps[index]
                HStack(spacing: Design.Space.actions) {
                    if step.succeeded {
                        Glyph.check.foregroundStyle(palette.success)
                    } else {
                        Circle().fill(Design.accent).frame(
                            width: Design.activeStepDiameter, height: Design.activeStepDiameter
                        )
                        .padding(Design.Space.detail)
                        .background(Design.accent.opacity(Design.Alpha.off), in: Circle()).frame(
                            width: Design.thumbDiameter, height: Design.thumbDiameter)
                    }
                    Text(verbatim: step.description ?? step.line).lineLimit(2)
                    let progress = strings.progressLine(step)
                    if !progress.isEmpty {
                        Text(verbatim: progress).figtree(Design.TypeSize.caption)
                            .foregroundStyle(palette.muted)
                    }
                }.figtree(Design.TypeSize.row).foregroundStyle(step.succeeded ? palette.muted : palette.ink)
            }
            HStack(spacing: Design.Space.group) {
                Button(strings.text(.stop), action: guide.stop).buttonStyle(Press(primary: true))
                Text(strings.copy(.stopHint)).figtree(Design.TypeSize.caption).foregroundStyle(palette.muted)
            }
        }
    }

    private var download: some View {
        let progress = guide.progress
        return card(Design.Space.inline) {
            HStack {
                Text(progress.size)
                Spacer()
                Text(progress.remaining)
            }.figtree(Design.TypeSize.caption).foregroundStyle(palette.muted)
            Meter(fraction: progress.fraction)
            Text(strings.copy(.closeHint)).figtree(Design.TypeSize.caption).foregroundStyle(palette.muted)
            HStack(spacing: Design.Space.actions) {
                if let action = progress.action { Button(strings.text(action), action: guide.transfer) }
                Button(strings.copy(.tour)) { guide.showTour?() }
            }.buttonStyle(Press())
        }
    }

    private var divider: some View {
        palette.shade.opacity(Design.Alpha.hairline).frame(height: 1).padding(.vertical, Design.Space.caption)
    }

    private func card<Content: View>(_ gap: CGFloat, @ViewBuilder content: () -> Content) -> some View {
        VStack(alignment: .leading, spacing: gap, content: content).frame(maxWidth: .infinity, alignment: .leading)
            .padding(.horizontal, Design.Space.section).padding(.vertical, Design.Space.group)
            .background(
                palette.shade.opacity(Design.Alpha.recessed), in: RoundedRectangle(cornerRadius: Design.cardRadius))
    }

    private func row(_ label: Strings.Label, _ selection: String, page: SettingsPage, detail: String? = nil) -> some View {
        Button {
            guide.page = page
            guide.showSettings?()
        } label: {
            VStack(alignment: .leading, spacing: 0) {
                HStack(spacing: Design.Space.compact) {
                    Text(strings.text(label))
                    Spacer()
                    Text(selection).foregroundStyle(palette.muted)
                    Glyph.chevron.foregroundStyle(palette.muted)
                }
                if let detail {
                    Text(detail).figtree(Design.TypeSize.caption).foregroundStyle(palette.muted).lineLimit(1)
                }
            }.figtree(Design.TypeSize.row).frame(minHeight: Design.menuRowHeight).contentShape(Rectangle())
        }
    }

    private func switches(_ settings: FreefallProtocol.Settings) -> some View {
        VStack(spacing: 0) {
            switchRow(.background, settings.background) {
                Task { await guide.select(Changes(\.background, !settings.background)) }
            }
        }
    }

    private func switchRow(_ label: Copy, _ on: Bool, _ toggle: @escaping () -> Void) -> some View {
        HStack(spacing: Design.Space.compact) {
            Text(strings.copy(label))
            Spacer(minLength: 0)
            Flip(on: on, label: strings.copy(label), action: toggle)
        }.figtree(Design.TypeSize.row).frame(minHeight: Design.menuRowHeight)
    }

    private var footer: some View {
        VStack(alignment: .leading, spacing: 0) {
            footerRow(.settings) { guide.showSettings?() }
            footerRow(.setup) { guide.showTour?() }
            footerRow(.quit) { guide.quit?() }
        }.padding(.top, Design.Space.caption).padding(.bottom, -Design.Space.compact)
    }

    private func footerRow(_ label: Strings.Label, _ action: @escaping () -> Void) -> some View {
        Button(action: action) {
            HStack(spacing: 0) {
                Text(strings.text(label))
                Spacer(minLength: 0)
            }.figtree(Design.TypeSize.row).frame(minHeight: Design.menuRowHeight).contentShape(Rectangle())
        }
    }
}

extension Strings {
    func activationDetail(_ settings: FreefallProtocol.Settings) -> String {
        let destination = "\(text(.settings)) > \(copy(.general))"
        let action: String =
            switch settings.activation {
            case .hold: text(.holdHint(name(settings.holdKey)))
            case .wake: copy(.wakePhraseHint)
            case .always: copy(.alwaysListeningHint)
            }
        return "\(action) · \(destination)"
    }
}
