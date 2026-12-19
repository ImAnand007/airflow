import FreefallSetup
import SwiftUI

package struct ModelRow {
    let title: String
    let size: String
    let installed: Bool
    package init(_ title: String, size: String, installed: Bool) {
        self.title = title
        self.size = size
        self.installed = installed
    }
}

struct Models: View {
    let guide: Guide
    @Environment(\.colorScheme) private var scheme
    private var rows: [ModelRow] {
        guide.modelSamples
            ?? guide.setup.transfers.map { transfer in
                ModelRow(
                    guide.strings.title(transfer.item),
                    size: ByteCountFormatter.string(fromByteCount: transfer.item.bytes, countStyle: .file),
                    installed: transfer.phase == .done)
            }
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            ForEach(Array(rows.enumerated()), id: \.offset) { index, row in
                SettingRow(title: row.title, hint: row.size) {
                    if row.installed {
                        HStack(spacing: Design.Space.compact) {
                            Glyph.check
                            Text(guide.strings.copy(.current))
                        }
                        .figtree(Design.TypeSize.detail, .semibold).foregroundStyle(Palette(scheme).success)
                    } else if guide.setup.allDone {
                        Button(guide.strings.copy(.download)) {
                            guard guide.setup.transfers.indices.contains(index) else { return }
                            guide.setup.downloadExtra(guide.setup.transfers[index].item.id)
                        }.buttonStyle(Press(height: Design.compactButton))
                    }
                }
            }
            if guide.setup.source != .development || guide.modelSamples != nil {
                if guide.setup.allDone {
                    Button(guide.strings.copy(.updates), action: guide.setup.checkForUpdates)
                        .buttonStyle(Press()).padding(.top, Design.Space.section)
                } else {
                    Strip(guide: guide)
                }
            } else {
                Text(guide.progress.title).foregroundStyle(Palette(scheme).muted)
            }
        }
    }
}
