import AirflowCore
import SwiftUI

/// The history card: what is kept on this Mac and the button that forgets it.
struct PrivacyHistory: View {
    let guide: Guide
    @Environment(\.colorScheme) private var scheme

    var body: some View {
        SettingsCard {
            PrivacyRow(title: guide.strings.copy(.history), hint: guide.strings(Text.hint), last: true) {
                HStack(spacing: Metrics.statusGap) {
                    status
                    Button(guide.strings.copy(.clearHistory)) {
                        Task { await guide.clearHistory() }
                    }
                    .buttonStyle(SoftButton(height: Metrics.clearHeight))
                    .disabled(guide.isCoreLost || guide.status.historyClear == .clearing)
                }
            }
        }
    }

    @ViewBuilder private var status: some View {
        switch guide.status.historyClear {
        case .idle:
            EmptyView()
        case .clearing:
            statusText(guide.strings.copy(.clearingHistory))
        case .failed:
            statusText(guide.strings.copy(.clearHistoryFailed), failed: true)
        case .cleared(let summary):
            statusText(summary.entries == 0 ? guide.strings.copy(.nothingCleared)
                                            : guide.strings.copy(.cleared(summary.entries)))
        }
    }

    private func statusText(_ text: String, failed: Bool = false) -> some View {
        let palette = Palette(scheme)

        return SwiftUI.Text(text).figtree(Design.TypeSize.caption)
            .foregroundStyle(failed ? palette.failure : palette.muted).fixedSize()
    }
}

private enum Metrics {
    static let clearHeight: CGFloat = 34
    static let statusGap: CGFloat = 12
}

private enum Text {
    static let hint = Phrase("Kept on this Mac to repeat what you already did.",
                             "Se guarda en esta Mac para repetir lo que ya hiciste.")
}
