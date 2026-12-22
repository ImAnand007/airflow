import Foundation

/// The notice and the license texts the app ships beside its resources, when they are there.
struct AboutDocs {
    struct Document: Identifiable {
        let id: String
        let title: Phrase
        let body: String
    }

    let documents: [Document]

    /// Reads the texts of the bundle, leaving out the ones it does not ship.
    static func read(from resources: URL = Design.resources) -> AboutDocs {
        let documents = [
            document("notice", Phrase("Notice", "Aviso"), resources.appending(path: "NOTICE")),
            document("license", Phrase("License", "Licencia"), resources.appending(path: "LICENSE"))
        ]

        return AboutDocs(documents: documents.compactMap { $0 })
    }

    private static func document(_ id: String, _ title: Phrase, _ url: URL) -> Document? {
        guard let body = text(url) else { return nil }

        return Document(id: id, title: title, body: body)
    }

    private static func text(_ url: URL) -> String? {
        guard let data = try? Data(contentsOf: url) else { return nil }

        let text = String(decoding: data, as: UTF8.self).trimmingCharacters(in: .whitespacesAndNewlines)

        return text.isEmpty ? nil : text
    }
}
