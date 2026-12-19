import Foundation
@testable import FreefallUI
import Testing

@Test func onboardingHeadingDoesNotHardCodeAPermissionCount() {
    #expect(!Strings(language: "en").copy(.title0).localizedCaseInsensitiveContains("two"))
    #expect(!Strings(language: "es").copy(.title0).localizedCaseInsensitiveContains("dos"))
}

@Test func onboardingIntroductionCoversVoiceKeyboardAndTouch() {
    let english = Strings(language: "en").copy(.intro0).localizedLowercase
    let spanish = Strings(language: "es").copy(.intro0).localizedLowercase

    for word in ["hear", "keyboard", "touch"] {
        #expect(english.contains(word))
    }

    for word in ["escuch", "teclado", "tocar"] {
        #expect(spanish.contains(word))
    }
}
