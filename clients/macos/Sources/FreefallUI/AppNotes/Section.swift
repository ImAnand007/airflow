import SwiftUI

struct NotesSection: View {
    let guide: Guide
    @Environment(\.colorScheme) private var scheme
    @Environment(\.snapshot) private var snapshot
    @State private var app = ""
    @State private var text = ""
    private var strings: Strings { guide.strings }
    private var palette: Palette { Palette(scheme) }

    var body: some View {
        VStack(alignment: .leading, spacing: Design.Space.section) {
            Text(strings.copy(.notesHint)).figtree(Design.TypeSize.row).foregroundStyle(palette.muted)
            ForEach(groups) { group in
                groupView(group)
            }
            if guide.notes.isEmpty {
                Text(strings.copy(.notesEmpty)).figtree(Design.TypeSize.row).foregroundStyle(palette.muted)
            }
            addRow
            limits
            if guide.notesError {
                Text(strings.copy(.notesError)).figtree(Design.TypeSize.caption).foregroundStyle(palette.failure)
            }
        }
    }

    private var groups: [NoteGroup] {
        var order: [String] = []
        var byKey: [String: [Int]] = [:]
        for (index, note) in guide.notes.enumerated() {
            let key = noteGroup(note)
            if byKey[key] == nil { order.append(key) }
            byKey[key, default: []].append(index)
        }
        return order.map { key in
            let offsets = byKey[key] ?? []
            let name = offsets.first.map { guide.notes[$0].appName } ?? key
            return NoteGroup(key: key, title: name.isEmpty ? key : name, offsets: offsets)
        }
    }

    private func groupView(_ group: NoteGroup) -> some View {
        VStack(alignment: .leading, spacing: Design.Space.compact) {
            Text(group.title).figtree(Design.TypeSize.body, .semibold)
            ForEach(group.offsets, id: \.self) { offset in
                noteRow(offset)
            }
        }
    }

    private func noteRow(_ offset: Int) -> some View {
        HStack(spacing: Design.Space.actions) {
            field(binding(offset)).frame(maxWidth: .infinity, alignment: .leading)
            Button(strings.copy(.removeNote)) { guide.removeNote(at: offset) }
                .buttonStyle(.plain).foregroundStyle(palette.muted).figtree(Design.TypeSize.detail, .medium)
        }.frame(minHeight: Design.menuRowHeight)
    }

    private var addRow: some View {
        VStack(alignment: .leading, spacing: Design.Space.compact) {
            HStack(spacing: Design.Space.actions) {
                field($app, placeholder: .noteAppPlaceholder).frame(width: Design.fieldWidth, alignment: .leading)
                field($text, placeholder: .noteTextPlaceholder).frame(maxWidth: .infinity, alignment: .leading)
                Button(strings.copy(.addNote), action: add).buttonStyle(Press(height: Design.compactButton))
                    .disabled(!canAdd)
            }
            Text(strings.copy(.notesAppsLimit)).figtree(Design.TypeSize.caption).foregroundStyle(palette.muted)
        }
    }

    private var limits: some View {
        Text(strings.copy(.notesPerAppLimit) + " " + strings.copy(.noteTooLong))
            .figtree(Design.TypeSize.caption).foregroundStyle(palette.muted)
    }

    @ViewBuilder private func field(_ value: Binding<String>, placeholder: Copy? = nil) -> some View {
        if snapshot {
            Text(value.wrappedValue.isEmpty ? (placeholder.map(strings.copy) ?? "") : value.wrappedValue)
                .figtree(Design.TypeSize.body)
        } else {
            TextField(placeholder.map(strings.copy) ?? "", text: value).textFieldStyle(.plain)
        }
    }

    private func binding(_ index: Int) -> Binding<String> {
        Binding(
            get: { guide.notes.indices.contains(index) ? guide.notes[index].text : "" },
            set: { guide.setNoteText($0, at: index) })
    }

    private var canAdd: Bool {
        guard !noteLine(app).isEmpty, !noteLine(text).isEmpty else { return false }
        let key = foldedNoteText(noteLine(app))
        let forApp = guide.notes.filter { noteGroup($0) == key }.count
        if forApp >= NoteLimits.notesPerApp { return false }
        let apps = Set(guide.notes.map(noteGroup)).count
        return forApp > 0 || apps < NoteLimits.apps
    }

    private func add() {
        guard guide.addNote(app: app, text: text) else { return }
        app = ""
        text = ""
    }
}

private struct NoteGroup: Identifiable {
    let key: String
    let title: String
    let offsets: [Int]
    var id: String { key }
}
