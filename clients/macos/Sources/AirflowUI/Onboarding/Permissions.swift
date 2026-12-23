import AirflowProtocol
import SwiftUI

struct OnboardingPermissions: View {
    let guide: Guide
    @Environment(\.colorScheme) private var scheme
    private var strings: Strings { guide.strings }

    var body: some View {
        VStack(spacing: Design.Space.brand) {
            StagePermissionRow(microphone, strings: strings)
            StagePermissionRow(accessibility, strings: strings)
            StagePermissionRow(inputMonitoring, strings: strings)
            StagePermissionRow(screenRecording, strings: strings)
            if let hint = guide.accessibilityHint {
                FlowText(hint, size: Design.TypeSize.detail)
                    .foregroundStyle(Palette(scheme).muted)
                    .frame(maxWidth: .infinity, alignment: .leading)
            }
            ReopenNote(guide: guide)
        }.frame(width: Design.stageCardWidth)
    }

    private var microphone: PermissionCard {
        let granted = guide.microphone
        let needsSettings = guide.permissionNeedsSettings(.microphone)
        return PermissionCard(
            icon: .microphone,
            title: strings.text(.microphone),
            purpose: strings.copy(.microphone),
            hint: needsSettings ? strings.copy(.microphoneSettingsHint) : nil,
            isGranted: granted,
            action: needsSettings ? strings.copy(.openSettings) : strings.text(.allow),
            label: Permission(kind: .microphone, granted: granted, needsSettings: needsSettings)
                .accessibility(in: strings),
            grant: { guide.request(.microphone) })
    }

    private var accessibility: PermissionCard {
        let granted = guide.accessibility
        return PermissionCard(
            icon: .pointer,
            title: strings.text(.accessibility),
            purpose: strings.copy(.access),
            hint: nil,
            isGranted: granted,
            action: strings.copy(.openSettings),
            label: Permission(kind: .accessibility, granted: granted, needsSettings: false)
                .accessibility(in: strings),
            grant: { guide.request(.accessibility) })
    }

    private var inputMonitoring: PermissionCard {
        let granted = guide.inputMonitoring
        return PermissionCard(
            icon: .keyboard,
            title: strings.text(.inputMonitoring),
            purpose: strings.copy(.monitorPurpose),
            hint: nil,
            isGranted: granted,
            action: strings.copy(.openSettings),
            label: Permission(kind: .inputMonitoring, granted: granted, needsSettings: false)
                .accessibility(in: strings),
            grant: { guide.request(.inputMonitoring) })
    }

    private var screenRecording: PermissionCard {
        let granted = guide.isScreenRecordingGranted
        return PermissionCard(
            icon: .display,
            title: strings.text(.recording),
            purpose: strings.copy(.recordingPurpose),
            hint: nil,
            isGranted: granted,
            action: strings.copy(.openSettings),
            label: PermissionAccessibility(
                identifier: "permission.screenRecording.\(granted ? "state" : "settings")",
                label: granted ? strings.text(.recording) : strings.copy(.openScreenRecording),
                value: strings.text(granted ? .granted : .needed)),
            grant: { guide.openScreenRecordingSettings() })
    }
}

private struct PermissionCard {
    let icon: Icon
    let title: String
    let purpose: String
    let hint: String?
    let isGranted: Bool
    let action: String
    let label: PermissionAccessibility
    let grant: () -> Void
}

private struct StagePermissionRow: View {
    let card: PermissionCard
    let strings: Strings
    @Environment(\.colorScheme) private var scheme
    private var palette: Palette { Palette(scheme) }

    init(_ card: PermissionCard, strings: Strings) {
        self.card = card
        self.strings = strings
    }

    var body: some View {
        StageRow(title: card.title, purpose: card.purpose, hint: card.hint) {
            IconView(card.icon, size: Design.iconSize, weight: Metrics.iconWeight, color: palette.muted)
        } trailing: {
            trailing
        }
    }

    @ViewBuilder private var trailing: some View {
        if card.isGranted {
            Text(strings.text(.granted)).figtree(Design.TypeSize.detail, .semibold).foregroundStyle(palette.success)
                .accessibilityLabel(card.label.label).accessibilityValue(card.label.value)
                .accessibilityIdentifier(card.label.identifier)
        } else {
            Button(card.action, action: card.grant).buttonStyle(StageButton()).fixedSize()
                .accessibilityLabel(card.label.label).accessibilityValue(card.label.value)
                .accessibilityIdentifier(card.label.identifier)
        }
    }
}

private enum Metrics {
    static let iconWeight: CGFloat = 1.9
}
