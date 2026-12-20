import SwiftUI

package struct RoutinesPage: View {
    let guide: Guide
    /// The state a snapshot plate draws instead of the core's file, always nil in the app.
    @MainActor package static var sample: RoutineSample?

    package var body: some View {
        SettingsScaffold(.routines, strings: guide.strings) {
            RoutinesSection(guide: guide, sample: RoutinesPage.sample)
        }
    }
}
