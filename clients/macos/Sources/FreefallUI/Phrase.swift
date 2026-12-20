/// One line of interface copy in both languages, declared beside the view that shows it.
struct Phrase: Hashable, Sendable {
    let en: String
    let es: String

    init(_ en: String, _ es: String) {
        self.en = en
        self.es = es
    }
}

extension Strings {
    /// Chooses the phrase for the interface language.
    func callAsFunction(_ phrase: Phrase) -> String {
        spanish ? phrase.es : phrase.en
    }
}
