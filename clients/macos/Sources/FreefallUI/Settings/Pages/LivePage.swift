import SwiftUI

struct LivePage: View {
    let guide: Guide

    var body: some View {
        SettingsScaffold(.live, strings: guide.strings) {
            VStack(alignment: .leading, spacing: SettingsDesign.pageGap) {
                LiveChoices(guide: guide)
                LiveChanges(strings: guide.strings)
                LiveNotice(strings: guide.strings)
            }.frame(maxWidth: .infinity, alignment: .leading)
        }
    }
}
