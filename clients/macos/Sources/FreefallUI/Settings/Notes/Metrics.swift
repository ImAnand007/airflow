import SwiftUI

/// The measurements of the notes page, as the design draws them.
enum NotesMetrics {
    static let gap: CGFloat = 14
    static let rowGap: CGFloat = 16
    static let rowPadding: CGFloat = 11
    static let rowBorder: CGFloat = 1
    static let nameWidth: CGFloat = 120
    static let nameSize: CGFloat = 14
    static let noteSize: CGFloat = 13
    static let noteLineHeight = 1.45
    static let noteGap: CGFloat = 4
    /// FlowText sets a line half a point below the design's line box, so the column lifts by it.
    static let noteRise: CGFloat = 0.5
    static let footerSize: CGFloat = 12.5
    /// SoftButton centres a line box a point taller than the design's, so its label drops; the pad lifts it back.
    static let buttonLift: CGFloat = 1
    static let editHeight: CGFloat = SettingsDesign.smallButtonHeight
    static let fieldGap: CGFloat = 8
    static let fieldRadius: CGFloat = SettingsDesign.buttonRadius
    static let fieldInset: CGFloat = SettingsDesign.selectLeading
    static let removeHit: CGFloat = 24
    static let removeIcon: CGFloat = 14
}

/// The copy of the notes page, in both languages.
enum NotesLabels {
    static let edit = Phrase("Edit", "Editar")
    static let done = Phrase("Done", "Listo")
    static let cancel = Phrase("Cancel", "Cancelar")
    static let addApp = Phrase("Add an app", "Agregar una app")

    static func summary(apps: Int) -> Phrase {
        Phrase("\(apps) of \(NoteLimits.apps) apps · up to \(NoteLimits.notesPerApp) notes per app, "
                + "\(NoteLimits.characters) characters each.",
               "\(apps) de \(NoteLimits.apps) apps · hasta \(NoteLimits.notesPerApp) notas por app, "
                + "\(NoteLimits.characters) caracteres cada una.")
    }
}
