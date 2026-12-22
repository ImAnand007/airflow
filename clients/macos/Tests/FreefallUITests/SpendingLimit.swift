import Testing
@testable import FreefallUI

@Test func theSpendingLimitOffersTheAmountsAndNoLimitInBothLanguages() {
    let english = SpendingLimitChoices.options(including: 10, strings: Strings(language: "en"))
    let spanish = SpendingLimitChoices.options(including: 10, strings: Strings(language: "es"))

    #expect(english.map(\.value) == [1, 5, 10, 25, 0])
    #expect(english.map(\.title) == ["US$ 1", "US$ 5", "US$ 10", "US$ 25", "No limit"])
    #expect(spanish.last?.title == "Sin límite")
}

@Test func aSavedSpendingLimitThatIsNotOfferedKeepsItsPlace() {
    let options = SpendingLimitChoices.options(including: 2.5, strings: Strings(language: "es"))

    #expect(options.map(\.value) == [1, 2.5, 5, 10, 25, 0])
    #expect(options[1].title == "US$ 2,5")
}

@Test func noSpendingLimitIsOfferedOnce() {
    let options = SpendingLimitChoices.options(including: 0, strings: Strings(language: "en"))

    #expect(options.map(\.value) == [1, 5, 10, 25, 0])
}

@Test func theSpendingLimitIsFoundOnTheBehaviorPage() {
    #expect(SettingsPage.behavior.matches("spending limit", strings: Strings(language: "en")))
    #expect(SettingsPage.behavior.matches("limite gasto", strings: Strings(language: "es")))
}
