import SwiftUI

/// The one-line field a note is edited in.
struct NotesEditField: View {
    @Binding var text: String
    let placeholder: String
    let snapshot: Bool
    @Environment(\.colorScheme) private var scheme

    var body: some View {
        let palette = Palette(scheme)
        let shape = RoundedRectangle(cornerRadius: NotesMetrics.fieldRadius)

        return Group {
            if snapshot {
                Text(text.isEmpty ? placeholder : text).figtree(NotesMetrics.noteSize)
                    .foregroundStyle(text.isEmpty ? palette.muted : palette.ink)
            } else {
                TextField(placeholder, text: $text).textFieldStyle(.plain).figtree(NotesMetrics.noteSize)
                    .foregroundStyle(palette.ink)
            }
        }
        .lineLimit(1)
        .padding(.horizontal, NotesMetrics.fieldInset)
        .frame(maxWidth: .infinity, minHeight: NotesMetrics.editHeight, alignment: .leading)
        .background(palette.paper.opacity(SettingsDesign.controlFill), in: shape)
        .overlay(shape.strokeBorder(palette.shade.opacity(SettingsDesign.controlBorder)))
    }
}

/// The button that drops one note, drawn as the close line of the design.
struct NotesRemoveButton: View {
    let label: String
    let action: () -> Void
    @Environment(\.colorScheme) private var scheme

    var body: some View {
        Button(action: action) {
            IconView(.close, size: NotesMetrics.removeIcon, color: Palette(scheme).muted)
                .frame(width: NotesMetrics.removeHit, height: NotesMetrics.editHeight)
                .contentShape(Rectangle())
        }
        .buttonStyle(.plain).accessibilityLabel(label)
    }
}

private extension Icon {
    static let close = Icon([.path("M6 6l12 12M18 6L6 18")])
}
