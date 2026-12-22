import SwiftUI

struct ModelsPage: View {
    let guide: Guide

    var body: some View {
        SettingsScaffold(.models, strings: guide.strings) {
            ModelLibrary(guide: guide)
        }
    }
}
