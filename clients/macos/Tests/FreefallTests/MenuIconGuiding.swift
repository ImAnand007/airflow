import FreefallProtocol
import Testing

@testable import Freefall

@Test func theCloudTakesTheBrandGradientWhileGuidingWithSteps() {
    let activity = MenuIconActivity(state: .idle, isGuiding: true, hasSteps: true,
                                    isConversing: false, isDownloading: false)

    #expect(MenuIcon.look(for: activity) == .brand)
}

@Test func theCloudStaysPlainWhileGuidingWithoutSteps() {
    let activity = MenuIconActivity(state: .idle, isGuiding: true, hasSteps: false,
                                    isConversing: false, isDownloading: false)

    #expect(MenuIcon.look(for: activity) == .template)
}

@Test func theCloudStaysPlainWhenTheCoreIsNotGuiding() {
    let activity = MenuIconActivity(state: .idle, isGuiding: false, hasSteps: true,
                                    isConversing: false, isDownloading: false)

    #expect(MenuIcon.look(for: activity) == .template)
}
