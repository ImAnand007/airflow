import FreefallCore
import FreefallProtocol
import SwiftUI

/// How many skills were learned in each app, and the buttons that share them, as the Learned page shows them.
struct LearnedSection: View {
    let guide: Guide
    @Environment(\.colorScheme) private var scheme
    private var strings: Strings { guide.strings }
    private var palette: Palette { Palette(scheme) }
    private var apps: [Learned.App] { guide.status.learned?.apps ?? [] }

    var body: some View {
        VStack(alignment: .leading, spacing: SettingsDesign.pageGap) {
            if !apps.isEmpty { known } else if guide.status.learned != nil { noneYet }
            ShippedSection(guide: guide)
            sharing
        }
        .task(id: guide.status.isReady) {
            await guide.listLearned()
        }
    }

    private var known: some View {
        SettingsSection(strings(LearnedWording.byApp)) {
            SettingsCard {
                ForEach(Array(apps.enumerated()), id: \.offset) { index, app in
                    SettingsRow(app.name, compact: true, last: index == apps.count - 1) {
                        caption(strings(LearnedWording.skills(app.skills)))
                    }
                }
            }
        }
    }

    private var noneYet: some View {
        FlowText(strings(LearnedWording.noneYet), size: Design.TypeSize.row)
            .foregroundStyle(palette.muted).frame(maxWidth: .infinity, alignment: .leading)
    }

    private var sharing: some View {
        SettingsSection(strings(LearnedWording.share)) {
            SettingsCard {
                row(.exporting, hint: LearnedWording.exportHint, isEnabled: !apps.isEmpty)
                row(.importing, hint: LearnedWording.importHint, isEnabled: true)
                SettingsRow(strings(LearnedWording.file), hint: strings(LearnedWording.fileHint), last: true) {
                    Button(strings(LearnedWording.reveal)) { LearnedFilePanel.reveal(guide.status.learned?.file ?? "") }
                        .buttonStyle(SoftButton()).disabled(apps.isEmpty)
                }
            }
        }
    }

    private func row(_ direction: LearnedSharing.Direction, hint: Phrase, isEnabled: Bool) -> some View {
        SettingsRow(strings(LearnedWording.title(direction)), hint: strings(hint)) {
            HStack(spacing: Metrics.statusGap) {
                if let status = LearnedWording.status(guide.status.learnedSharing, of: direction) {
                    caption(strings(status), failed: guide.status.learnedSharing == .failed(direction))
                }
                Button(strings(LearnedWording.button(direction))) { share(direction) }
                    .buttonStyle(SoftButton()).disabled(!isEnabled || !guide.canShareLearned)
            }
        }
    }

    private func caption(_ text: String, failed: Bool = false) -> some View {
        Text(text).figtree(Design.TypeSize.caption)
            .foregroundStyle(failed ? palette.failure : palette.muted).fixedSize()
    }

    private func share(_ direction: LearnedSharing.Direction) {
        Task {
            let name = strings(LearnedWording.fileName)
            guard let file = await LearnedFilePanel.choose(for: direction, named: name) else { return }

            await guide.shareLearned(direction, file: file)
        }
    }
}

private enum Metrics {
    static let statusGap: CGFloat = 12
}
