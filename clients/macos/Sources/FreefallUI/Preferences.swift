import SwiftUI

/// The settings window: the sidebar and the page it selects.
package struct Preferences: View {
    let guide: Guide

    package init(_ guide: Guide) { self.guide = guide }

    package var body: some View {
        HStack(alignment: .top, spacing: 0) {
            SettingsSidebar(guide: guide)
            page.frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
        }
        .padding(SettingsDesign.border)
        .frame(width: SettingsDesign.window.width, height: SettingsDesign.window.height)
        .glass(Design.settingsRadius)
    }

    @ViewBuilder private var page: some View {
        switch guide.page {
        case .general: GeneralPage(guide: guide)
        case .profile: ProfilePage(guide: guide)
        case .notes: NotesPage(guide: guide)
        case .routines: RoutinesPage(guide: guide)
        case .learned: LearnedPage(guide: guide)
        case .behavior: BehaviorPage(guide: guide)
        case .screen: ScreenPage(guide: guide)
        case .privacy: PrivacyPage(guide: guide)
        case .account: AccountPage(guide: guide)
        case .providers: ProvidersPage(guide: guide)
        case .live: LivePage(guide: guide)
        case .models: ModelsPage(guide: guide)
        case .usage: UsagePage(guide: guide)
        case .about: AboutPage(guide: guide)
        }
    }
}
