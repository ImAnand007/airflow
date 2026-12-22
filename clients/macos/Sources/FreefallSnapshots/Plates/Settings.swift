import FreefallCore
import FreefallProtocol
import FreefallSetup
import FreefallUI
import SwiftUI

extension Gallery {
    /// One plate per settings page, each with the state the design draws.
    static func settings() throws {
        for page in SettingsPage.allCases {
            let guide = try settingsSample(page)
            guide.page = page
            try render(Preferences(guide), "settings-" + page.rawValue)
        }
    }

    private static func settingsSample(_ page: SettingsPage) throws -> Guide {
        switch page {
        case .general: try generalSample()
        case .profile: try profileSample()
        case .notes: try notesSample()
        case .routines: try routinesSample()
        case .learned: try learnedSample()
        case .behavior: try behaviorSample()
        case .screen: try screenSample()
        case .privacy: try privacySample()
        case .account: try accountSample()
        case .providers: try providersSample()
        case .live: try liveSample()
        case .models: try modelsSample()
        case .usage: try usageSample()
        case .about: try aboutSample()
        }
    }
}
