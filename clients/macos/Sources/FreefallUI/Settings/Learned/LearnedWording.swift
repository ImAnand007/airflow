import FreefallCore
import FreefallProtocol

/// What the Learned page says, in both languages.
enum LearnedWording {
    static let byApp = Phrase("By app", "Por app")
    static let share = Phrase("Share", "Compartir")
    static let noneYet = Phrase("I have not learned a skill yet.", "Todavía no aprendí ninguna habilidad.")
    static let shippedHeading = Phrase("Ready-made", "Ya incluidas")
    static let useShipped = Phrase("Use the skills that come with Freefall", "Usar las habilidades que trae Freefall")
    static let useShippedHint = Phrase(
        "They were seen to work before they shipped. Yours come first, and one I use here becomes yours.",
        "Se vieron funcionar antes de incluirlas. Las tuyas van primero, y la que uso acá pasa a ser tuya.")
    static let exportHint = Phrase(
        "What worked, without what you typed, your files or your details. It is plain text: read it before you send it.",
        "Lo que funcionó, sin lo que escribiste, tus archivos ni tus datos. Es texto: leelo antes de mandarlo.")
    static let importHint = Phrase(
        "I keep what I already know. If a new skill fails twice here, I stop using it.",
        "Lo que ya sé queda como está. Si una habilidad nueva falla dos veces acá, dejo de usarla.")
    static let file = Phrase("The file", "El archivo")
    static let fileHint = Phrase("You can read it, correct it or delete it.", "Podés leerlo, corregirlo o borrarlo.")
    static let reveal = Phrase("Show in Finder", "Mostrar en el Finder")
    static let fileName = Phrase("Freefall skills", "Habilidades de Freefall")

    static func title(_ direction: LearnedSharing.Direction) -> Phrase {
        switch direction {
        case .exporting: Phrase("Export what I learned", "Exportar lo que aprendí")
        case .importing: Phrase("Import from another person", "Importar de otra persona")
        }
    }

    static func button(_ direction: LearnedSharing.Direction) -> Phrase {
        switch direction {
        case .exporting: Phrase("Export…", "Exportar…")
        case .importing: Phrase("Import…", "Importar…")
        }
    }

    static func skills(_ count: Int) -> Phrase {
        count == 1 ? Phrase("1 skill", "1 habilidad") : Phrase("\(count) skills", "\(count) habilidades")
    }

    /// How many of the skills that came with Freefall can run here, nothing while they are off or not counted.
    static func shipped(_ learned: Learned?, isOn: Bool) -> Phrase? {
        isOn ? learned?.shipped.map(skills) : nil
    }

    /// What the last file came to, said beside the button that started it.
    static func status(_ sharing: LearnedSharing, of direction: LearnedSharing.Direction) -> Phrase? {
        switch sharing {
        case .running(direction): Phrase("Working…", "Un momento…")
        case .failed(direction): failure(direction)
        case .done(direction, let count): done(direction, count)
        default: nil
        }
    }

    private static func failure(_ direction: LearnedSharing.Direction) -> Phrase {
        switch direction {
        case .exporting: Phrase("I could not export it", "No pude exportarlo")
        case .importing: Phrase("I found no skills in it", "No encontré habilidades ahí")
        }
    }

    private static func done(_ direction: LearnedSharing.Direction, _ count: Int) -> Phrase {
        let counted = skills(count)

        return switch direction {
        case .exporting: Phrase("\(counted.en) exported", "Exporté \(counted.es)")
        case .importing where count == 0: Phrase("Nothing new in it", "No trajo nada nuevo")
        case .importing: Phrase("\(counted.en) added", "Sumé \(counted.es)")
        }
    }
}
