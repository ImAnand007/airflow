import Testing
@testable import FreefallUI

@Test @MainActor func theDismissButtonSpeaksTheInterfaceLanguage() {
    let english = Bubble(.answer("ok"), strings: Strings(language: "en")) { _ in }
    let spanish = Bubble(.answer("ok"), strings: Strings(language: "es-AR")) { _ in }

    #expect(english.dismissLabel == "Close")
    #expect(spanish.dismissLabel == "Cerrar")
}
