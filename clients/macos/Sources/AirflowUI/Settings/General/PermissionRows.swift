import AirflowProtocol
import SwiftUI

/// The four macOS permissions, each with its state and its next step.
struct PermissionRows: View {
    let guide: Guide

    var body: some View {
        PermissionSummaryRow(summary: entry(.microphone), strings: guide.strings, last: false)
        PermissionSummaryRow(summary: entry(.accessibility), strings: guide.strings, last: false)
        PermissionSummaryRow(summary: entry(.inputMonitoring), strings: guide.strings, last: false)
        PermissionSummaryRow(summary: screenRecording, strings: guide.strings, last: true)
    }

    private func entry(_ kind: PermissionKind) -> PermissionSummary {
        let strings = guide.strings
        let needsSettings = guide.permissionNeedsSettings(kind)

        return PermissionSummary(
            title: strings.text(name(kind)),
            hint: kind == .accessibility ? guide.accessibilityHint ?? "" : "",
            granted: guide.isPermissionGranted(kind),
            actionTitle: needsSettings ? strings.copy(.openSettings) : strings.text(.allow),
            action: { guide.request(kind) }
        )
    }

    private var screenRecording: PermissionSummary {
        let strings = guide.strings

        return PermissionSummary(
            title: strings.text(.recording),
            hint: strings(Words.screenRecordingHint),
            granted: guide.isScreenRecordingGranted,
            actionTitle: strings.copy(.openSettings),
            action: { guide.openScreenRecordingSettings() }
        )
    }

    private func name(_ kind: PermissionKind) -> Strings.Label {
        switch kind {
        case .microphone: .microphone
        case .accessibility: .accessibility
        case .inputMonitoring: .inputMonitoring
        }
    }
}

private struct PermissionSummary {
    let title: String
    let hint: String
    let granted: Bool
    let actionTitle: String
    let action: () -> Void
}

private struct PermissionSummaryRow: View {
    let summary: PermissionSummary
    let strings: Strings
    let last: Bool

    var body: some View {
        GeneralRow(summary.title, hint: summary.hint, compact: true, last: last) {
            if summary.granted {
                StatusPill(strings.text(.granted), tone: .good)
            } else {
                HStack(spacing: Metrics.actionGap) {
                    StatusPill(strings(Words.missing), tone: .caution)
                    Button(summary.actionTitle, action: summary.action)
                        .buttonStyle(SoftButton(height: SettingsDesign.smallButtonHeight))
                }
            }
        }
        .fixedSize(horizontal: false, vertical: true)
    }
}

private enum Metrics {
    static let actionGap: CGFloat = 10
}

private enum Words {
    static let missing = Phrase("Missing", "Falta")
    static let screenRecordingHint = Phrase(
        "Without this I cannot see the window. macOS asks for it again on every version.",
        "Sin esto no puedo ver la ventana. macOS lo pide de nuevo en cada versión.")
}
