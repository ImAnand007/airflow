import AirflowProtocol
import SwiftUI

/// The local models page: the models, the memory toggle and the update action.
struct ModelLibrary: View {
    let guide: Guide
    @Environment(\.colorScheme) private var scheme

    var body: some View {
        let entries = ModelEntries.entries(guide)

        return VStack(alignment: .leading, spacing: Metrics.pageGap) {
            library(entries)
            memory
            footer
        }
    }

    @ViewBuilder private func library(_ entries: [ModelEntry]) -> some View {
        if entries.isEmpty {
            Text(guide.progress.title).figtree(Metrics.noteSize).foregroundStyle(Palette(scheme).muted)
        } else {
            SettingsCard {
                ForEach(Array(entries.enumerated()), id: \.element.id) { index, entry in
                    ModelItemRow(entry: entry, strings: guide.strings, last: index == entries.count - 1) {
                        guide.setup.downloadExtra(entry.id)
                    }
                }
            }
        }
    }

    private var memory: some View {
        SettingsSection(guide.strings(MemoryCopy.section)) {
            SettingsCard {
                SettingsRow(guide.strings(MemoryCopy.title), hint: guide.strings(MemoryCopy.hint), last: true) {
                    Flip(on: idleRelease, label: guide.strings(MemoryCopy.title)) {
                        Task { await guide.select(Changes(\.idleRelease, !idleRelease)) }
                    }.disabled(guide.isCoreLost)
                }
            }
        }
    }

    @ViewBuilder private var footer: some View {
        if guide.setup.allDone {
            Button(guide.strings.copy(.updates), action: guide.setup.checkForUpdates).buttonStyle(SoftButton())
        } else {
            Button(guide.strings.text(guide.progress.action ?? .pause), action: guide.transfer).buttonStyle(SoftButton())
        }
    }

    private var idleRelease: Bool { guide.status.settings?.idleRelease ?? true }
}

private enum MemoryCopy {
    static let section = Phrase("Memory", "Memoria")
    static let title = Phrase(
        "Let go of the models when I am not using them", "Soltar los modelos si no los uso")
    static let hint = Phrase(
        "After 10 minutes without orders I free the memory; they come back when you speak.",
        "A los 10 minutos sin órdenes libero la memoria; vuelven cuando hablás.")
}

private enum Metrics {
    static let pageGap: CGFloat = 14
    static let noteSize: CGFloat = 13
}
