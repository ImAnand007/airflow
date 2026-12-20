import SwiftUI

package struct AccountPage: View {
    let guide: Guide
    /// What the offline renderer shows when a snapshot cannot read the Mac; nil in the app.
    @MainActor package static var sample: AccountSample?

    package var body: some View {
        SettingsScaffold(.account, strings: guide.strings) {
            Planner(guide: guide, sample: AccountPage.sample)
        }
    }
}
