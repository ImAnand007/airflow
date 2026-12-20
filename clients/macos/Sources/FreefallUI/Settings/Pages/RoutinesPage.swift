import SwiftUI

struct RoutinesPage: View {
    let guide: Guide

    var body: some View {
        SettingsScaffold(.routines, strings: guide.strings) {
            RoutinesSection(guide: guide)
        }
    }
}
