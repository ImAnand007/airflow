import SwiftUI

struct LearnedPage: View {
    let guide: Guide

    var body: some View {
        SettingsScaffold(.learned, strings: guide.strings) {
            LearnedSection(guide: guide)
        }
    }
}
