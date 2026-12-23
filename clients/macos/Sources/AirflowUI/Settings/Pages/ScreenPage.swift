import AirflowProtocol
import SwiftUI

struct ScreenPage: View {
    let guide: Guide

    var body: some View {
        SettingsScaffold(.screen, strings: guide.strings) {
            if let settings = guide.status.settings {
                ScreenSeeSection(settings: settings, strings: guide.strings) { changes in
                    Task { await guide.select(changes) }
                }
                .disabled(guide.isCoreLost)
                ScreenCost(strings: guide.strings)
                ScreenVerifySection(guide: guide, settings: settings, strings: guide.strings, select: select)
                    .disabled(guide.isCoreLost)
            }
        }
    }

    private func select(_ field: WritableKeyPath<Changes, Bool?>, _ value: Bool) {
        Task { await guide.select(Changes(field, value)) }
    }
}
