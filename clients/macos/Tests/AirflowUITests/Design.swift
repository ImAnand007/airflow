import Foundation
import AirflowCore
import AirflowProtocol
@testable import AirflowUI
import SwiftUI
import Testing

@Test func sharedAndArtboardMeasurementsMatchTheFixture() {
    #expect(Design.welcome == CGSize(width: 940, height: 588))
    #expect(Design.preferences == CGSize(width: 1080, height: 716))
    #expect(Design.stage == 520 && Design.sidebar == 208 && Design.panel == 340)
    #expect(Design.pillRadius == 22 && Design.bubbleWidth == 252 && Design.control == 44)
    #expect(Design.ringWidth == 1.5 && Design.halo == 5 && Design.bottom == 96)
    #expect(Design.accent == Design.color(0xE8742A) && Design.desk == Design.color(0xF1EFEC))
    #expect(Design.peach == Design.color(0xFFC98F) && Design.orange == Design.color(0xFF8A3D))
    #expect(Design.rose == Design.color(0xF58FB0) && Design.cloudStop == 0.55)
    #expect(Design.wordDuration == 0.55 && Design.wordLift == 10 && Design.wordBlur == 3)
    #expect(Design.glassShadow.blur == 60 && Design.glassShadow.y == 24 && Design.glassShadow.alpha == 0.10)
    #expect(Design.pillShadow.blur == 30 && Design.pillShadow.y == 10 && Design.pillShadow.alpha == 0.12)
    #expect(Design.pillTint == 0.74 && Design.glassTint == 0.64)
    #expect(Design.pillBorder == 0.95 && Design.glassBorder == 0.92)
    #expect(Design.auraWidth == 0.62 && Design.auraHeight == 2.6 && Design.auraBlur == 9)
    #expect(Design.speakDuration == 2.8 && Design.inviteDuration == 1.6)
}

@Test func mainMatchesTheStageAndNavigationFixture() {
    #expect(Design.keyWidth == 104 && Design.keyHeight == 64 && Design.keyRadius == 16)
    #expect(Design.TypeSize.title == 28 && Design.TypeSize.lead == 15)
    #expect(Design.Space.welcome == 34 && Design.Space.top == 30 && Design.Space.stage == 26)
    #expect(Design.introHeight == 176 && Design.strip == 56 && Design.progressHeight == 3)
}

@Test func menuAndSettingsMatchTheirControlFixtures() {
    #expect(Design.panelRadius == 20 && Design.menuRowHeight == 36)
    #expect(Design.toggleSize == CGSize(width: 38, height: 22) && Design.thumbDiameter == 18)
    #expect(Design.settingsRadius == 24 && Design.settingHeight == 52)
    #expect(Design.TypeSize.tab == 22 && Design.TypeSize.row == 13.5)
    #expect(Design.segmentHeight == 38 && Design.plannerHeight == 74)
}

@Test func liveSpeechImmediatelyIncludesTheNewestWordsAndCorrections() {
    let words = (1...80).map(String.init)
    let phrase = words.joined(separator: " ")
    #expect(Speech.liveText(phrase) == words.suffix(32).joined(separator: " "))
    #expect(Speech.liveText(phrase + " corrected words").hasSuffix("80 corrected words"))
    #expect(Speech.liveText("shorter revision") == "shorter revision")
}

@Test func partialUpdatesKeepVisibleWordIdentities() {
    let first = SpokenWord.split("open the")
    let next = SpokenWord.split("open the the file")
    #expect(next.prefix(2).map(\.id) == first.map(\.id))
    #expect(Set(next.map(\.id)).count == 4)
    #expect(next.map { $0.delay(after: first.count, interval: 0.2) } == [nil, nil, 0, 0.2])
}

@Test func auraFollowsSpeechPeaksAndReturnsToRest() {
    #expect(Aura.level(0).scale == 0.22)
    #expect(abs(Aura.level(0.66).scale - 1.55) < 0.001)
    #expect(Aura.level(0.66).opacity == 1)
    #expect(abs(Aura.level(1).opacity - 0.45) < 0.001)
}

@Test func bundledNoticesStayAvailableWithoutAnExternalLicenseButton() throws {
    let labels = Copy.allCases.map(\.translations)
    #expect(!labels.contains { $0.en == "Licenses" || $0.es == "Licencias" })
    for path in ["Fonts/Figtree-OFL.txt", "Providers/LICENSE"] {
        let notice = try String(contentsOf: Design.resources.appending(path: path), encoding: .utf8)
        #expect(notice.contains("Copyright"))
    }
}

@Test(arguments: [true, false]) @MainActor func aButtonThatIsOffLooksOff(isPrimary: Bool) throws {
    let button = Button("Save") {}.buttonStyle(Press(primary: isPrimary))

    let changes = try Drawing(AnyView(button)).rowsThatDiffer(from: try Drawing(AnyView(button.disabled(true))))

    #expect(changes == 1)
}
