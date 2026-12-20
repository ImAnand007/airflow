import Testing
@testable import FreefallUI

@Test func anEmptySearchKeepsEveryPage() {
    let english = Strings(language: "en")

    #expect(SettingsPage.allCases.allSatisfy { $0.matches("", strings: english) })
    #expect(SettingsPage.allCases.allSatisfy { $0.matches("   ", strings: english) })
}

@Test func theSearchMatchesATitleOrAKeywordAndLeavesTheRestOut() {
    let english = Strings(language: "en")

    #expect(SettingsPage.privacy.matches("privacy", strings: english))
    #expect(SettingsPage.general.matches("microphone", strings: english))
    #expect(!SettingsPage.about.matches("microphone", strings: english))
}

@Test func theSearchIgnoresCaseAccentsAndSurroundingSpace() {
    let english = Strings(language: "en")
    let spanish = Strings(language: "es")

    #expect(SettingsPage.privacy.matches("  PRIVACY  ", strings: english))
    #expect(SettingsPage.general.matches("microfono", strings: spanish))
    #expect(SettingsPage.general.matches("micrófono", strings: spanish))
    #expect(SettingsPage.live.matches("conversacion", strings: spanish))
    #expect(SettingsPage.live.matches("conversación", strings: spanish))
}

@Test func theSearchAnswersInBothLanguages() {
    let english = Strings(language: "en")
    let spanish = Strings(language: "es")

    #expect(SettingsPage.models.matches("download", strings: english))
    #expect(SettingsPage.models.matches("bajar", strings: spanish))
    #expect(!SettingsPage.models.matches("bajar", strings: english))
}

@Test func aQueryThatMatchesNoPageLeavesEveryPageOut() {
    let english = Strings(language: "en")

    #expect(SettingsPage.allCases.allSatisfy { !$0.matches("zzzznothing", strings: english) })
}
