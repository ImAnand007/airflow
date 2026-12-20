import FreefallProtocol
@testable import FreefallUI
import Testing

@Test func theLanguageMenuNamesEverySpokenLanguageAndKeepsAutomatic() throws {
    let spoken = ["bg", "hr", "cs", "da", "nl", "en", "et", "fi", "fr", "de", "el", "hu", "it",
                  "lv", "lt", "mt", "pl", "pt", "ro", "sk", "sl", "es", "sv", "ru", "uk"]
    let english = Strings(language: "en")
    let spanish = Strings(language: "es-AR")
    let choices = Preference.languages(spoken + ["auto", "fr"], selected: "fr", strings: english).choices
    #expect(choices.first?.changes.language == "auto")
    #expect(choices.filter(\.checked).count == 1)
    #expect(choices.first(where: \.checked)?.changes.language == "fr")
    #expect(choices.count == spoken.count + 1)
    #expect(Set(choices.map(\.title)).count == choices.count)
    for code in spoken {
        #expect(english.name(code) != code)
        #expect(spanish.name(code) != code)
    }
    let saved = Preference.languages([], selected: "fr", strings: spanish).choices
    #expect(saved.first?.title == "Automático")
    #expect(saved.last?.checked == true)
    #expect(saved.last?.title == spanish.name("fr"))
}
