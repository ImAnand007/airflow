import SwiftUI

struct BehaviorPage: View {
    let guide: Guide

    var body: some View {
        SettingsScaffold(.behavior, strings: guide.strings) {
            BehaviorContent(guide: guide)
        }
    }
}
