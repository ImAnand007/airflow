import AirflowProtocol
import SwiftUI

/// How the person speaks to Airflow and what the app may touch on this Mac.
struct GeneralContent: View {
    let guide: Guide

    var body: some View {
        VStack(alignment: .leading, spacing: SettingsDesign.pageGap) {
            if let settings = guide.status.settings {
                speaking(settings)
            }
            SettingsCard {
                LoginRow(guide: guide)
            }
            macPermissions
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    private func speaking(_ settings: AirflowProtocol.Settings) -> some View {
        let holdsKey = settings.activation == .hold

        return SettingsSection(guide.strings(Words.speak)) {
            SettingsCard {
                LanguageRow(guide: guide, settings: settings, last: !holdsKey)
                ActivationRow(guide: guide, last: !holdsKey)
                if holdsKey {
                    HoldKeyRow(guide: guide, settings: settings)
                }
            }
            if let warning = guide.strings.activationWarning(for: settings.activation) {
                SettingsNotice(warning)
            }
        }
    }

    private var macPermissions: some View {
        SettingsSection(guide.strings(Words.macPermissions)) {
            SettingsCard {
                PermissionRows(guide: guide)
            }
            ReopenNote(guide: guide)
        }
    }
}

private enum Words {
    static let speak = Phrase("Speak", "Hablar")
    static let macPermissions = Phrase("macOS permissions", "Permisos de macOS")
}

/// The switch that opens Airflow with the session.
private struct LoginRow: View {
    let guide: Guide

    var body: some View {
        GeneralRow(guide.strings.copy(.launchAtLogin), last: true) {
            Flip(on: guide.launchAtLogin, label: guide.strings.copy(.launchAtLogin)) {
                guide.setLaunchAtLogin(!guide.launchAtLogin)
            }
        }
    }
}
