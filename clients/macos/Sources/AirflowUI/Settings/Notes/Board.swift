import SwiftUI

/// The app notes: one row per app with its standing instructions, and the editing of them.
struct NotesBoard: View {
    let guide: Guide
    @Environment(\.colorScheme) private var scheme
    @Environment(\.snapshot) private var snapshot
    @State private var editing: String?
    @State private var addedNote = ""
    @State private var draft = NotesDraft()
    @State private var isAdding = false
    @State private var message: Copy?

    private var strings: Strings { guide.strings }
    private var palette: Palette { Palette(scheme) }

    var body: some View {
        VStack(alignment: .leading, spacing: NotesMetrics.gap) {
            card
            if let notice = message ?? (guide.notesError ? .notesError : nil) {
                FlowText(strings.copy(notice), size: NotesMetrics.footerSize).foregroundStyle(palette.failure)
            }
            footer
        }
    }

    private var card: some View {
        SettingsCard {
            if groups.isEmpty && !isAdding { emptyState }
            ForEach(groups) { group in
                appRow(group, last: isLast(group))
            }
            if isAdding { draftRow }
        }
    }

    private var emptyState: some View {
        FlowText(strings.copy(.notesEmpty), size: NotesMetrics.noteSize).foregroundStyle(palette.muted)
            .padding(.vertical, NotesMetrics.rowPadding).frame(maxWidth: .infinity, alignment: .leading)
    }

    private func appRow(_ group: NotesAppGroup, last: Bool) -> some View {
        let bordered = !last || isAdding
        return HStack(alignment: .top, spacing: NotesMetrics.rowGap) {
            Text(group.title).figtree(NotesMetrics.nameSize, .medium).foregroundStyle(palette.ink)
                .frame(width: NotesMetrics.nameWidth, alignment: .leading)
            if editing == group.key { editor(group) } else { instructions(group) }
            control(group)
        }
        .padding(.vertical, NotesMetrics.rowPadding)
        .padding(.bottom, bordered ? NotesMetrics.rowBorder : 0)
        .frame(maxWidth: .infinity, alignment: .leading)
        .overlay(alignment: .bottom) { divider(hidden: !bordered) }
    }

    private func instructions(_ group: NotesAppGroup) -> some View {
        VStack(alignment: .leading, spacing: NotesMetrics.noteGap) {
            ForEach(group.offsets, id: \.self) { offset in
                FlowText(guide.notes[offset].text, size: NotesMetrics.noteSize,
                         lineHeight: NotesMetrics.noteLineHeight)
                    .foregroundStyle(palette.ink)
                    .frame(maxWidth: .infinity, alignment: .leading)
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .offset(y: -NotesMetrics.noteRise)
    }

    private func editor(_ group: NotesAppGroup) -> some View {
        VStack(alignment: .leading, spacing: NotesMetrics.noteGap) {
            ForEach(group.offsets, id: \.self) { offset in
                HStack(spacing: NotesMetrics.fieldGap) {
                    NotesEditField(text: noteTextBinding(offset), placeholder: "", snapshot: snapshot)
                    NotesRemoveButton(label: strings.copy(.removeNote)) { guide.removeNote(at: offset) }
                }
            }
            HStack(spacing: NotesMetrics.fieldGap) {
                NotesEditField(text: $addedNote, placeholder: strings.copy(.noteTextPlaceholder),
                               snapshot: snapshot)
                Button { addNote(to: group) } label: { buttonLabel(strings.copy(.addNote)) }
                    .buttonStyle(SoftButton(height: NotesMetrics.editHeight))
                    .disabled(noteLine(addedNote).isEmpty)
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    @ViewBuilder private func control(_ group: NotesAppGroup) -> some View {
        if editing == group.key {
            Button { finishEditing() } label: { buttonLabel(strings(NotesLabels.done)) }
                .buttonStyle(SoftButton(height: NotesMetrics.editHeight))
        } else {
            Button { beginEditing(group) } label: { buttonLabel(strings(NotesLabels.edit)) }
                .buttonStyle(SoftButton(height: NotesMetrics.editHeight))
        }
    }

    private func buttonLabel(_ title: String) -> some View {
        Text(title).padding(.bottom, NotesMetrics.buttonLift)
    }

    private var draftRow: some View {
        HStack(alignment: .top, spacing: NotesMetrics.rowGap) {
            NotesEditField(text: $draft.app, placeholder: strings.copy(.noteAppPlaceholder), snapshot: snapshot)
                .frame(width: NotesMetrics.nameWidth)
            NotesEditField(text: $draft.text, placeholder: strings.copy(.noteTextPlaceholder), snapshot: snapshot)
            HStack(spacing: NotesMetrics.fieldGap) {
                Button { cancelDraft() } label: { buttonLabel(strings(NotesLabels.cancel)) }
                    .buttonStyle(SoftButton(height: NotesMetrics.editHeight))
                Button { addDraft() } label: { buttonLabel(strings.copy(.add)) }
                    .buttonStyle(SoftButton(height: NotesMetrics.editHeight))
                    .disabled(!canAddDraft)
            }
        }
        .padding(.vertical, NotesMetrics.rowPadding)
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    private var footer: some View {
        HStack(spacing: NotesMetrics.rowGap) {
            FlowText(strings(NotesLabels.summary(apps: groups.count)), size: NotesMetrics.footerSize)
                .foregroundStyle(palette.muted)
            Spacer(minLength: 0)
            Button { beginDraft() } label: { buttonLabel(strings(NotesLabels.addApp)) }
                .buttonStyle(SoftButton())
        }
    }

    @ViewBuilder private func divider(hidden: Bool) -> some View {
        if !hidden {
            palette.shade.opacity(SettingsDesign.divider).frame(height: 1)
        }
    }

    private var groups: [NotesAppGroup] {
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
            return NotesAppGroup(key: key, title: name.isEmpty ? key : name, offsets: offsets)
        }
    }

    private func isLast(_ group: NotesAppGroup) -> Bool { groups.last?.key == group.key }

    private func noteTextBinding(_ offset: Int) -> Binding<String> {
        Binding(
            get: { guide.notes.indices.contains(offset) ? guide.notes[offset].text : "" },
            set: { guide.setNoteText($0, at: offset) })
    }

    private func beginEditing(_ group: NotesAppGroup) {
        addedNote = ""
        message = nil
        editing = group.key
    }

    private func finishEditing() {
        addedNote = ""
        editing = nil
    }

    private func beginDraft() {
        draft = NotesDraft()
        message = nil
        isAdding = true
    }

    private func cancelDraft() {
        draft = NotesDraft()
        isAdding = false
    }

    private var canAddDraft: Bool {
        !noteLine(draft.app).isEmpty && !noteLine(draft.text).isEmpty
    }

    private func addNote(to group: NotesAppGroup) {
        let text = addedNote
        guard !noteLine(text).isEmpty else { return }
        guard guide.addNote(app: group.title, text: text) else {
            message = describeRefusal(app: group.title, text: text)
            return
        }
        addedNote = ""
        message = nil
    }

    private func addDraft() {
        guard canAddDraft else { return }
        guard guide.addNote(app: draft.app, text: draft.text) else {
            message = describeRefusal(app: draft.app, text: draft.text)
            return
        }
        draft = NotesDraft()
        isAdding = false
        message = nil
    }

    private func describeRefusal(app: String, text: String) -> Copy {
        let note = AppNote(bundleID: "", appName: noteLine(app), text: noteLine(text))
        do {
            _ = try addingNote(guide.notes, note)
            return .notesError
        } catch NoteError.perAppLimit {
            return .notesPerAppLimit
        } catch NoteError.appsLimit {
            return .notesAppsLimit
        } catch NoteError.tooLong {
            return .noteTooLong
        } catch {
            return .notesError
        }
    }
}

private struct NotesAppGroup: Identifiable {
    let key: String
    let title: String
    let offsets: [Int]
    var id: String { key }
}

private struct NotesDraft {
    var app = ""
    var text = ""
}
