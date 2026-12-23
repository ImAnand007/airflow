/// The name this Mac's System Settings gives the permission to read and use other apps.
package enum AccessibilityPane: Equatable, Sendable {
    /// Accessibility, up to macOS 26.
    case accessibility
    /// Device Control and Data Access, in macOS 27.0 to 27.2.
    case deviceControl
    /// System & App Protection Override, since macOS 27.3, which lists the apps it covers and warns more.
    case protectionOverride

    /// The pane of one macOS release.
    package init(major: Int, minor: Int) {
        self = switch (major, minor) {
        case (...26, _): .accessibility
        case (27, ..<3): .deviceControl
        default: .protectionOverride
        }
    }

    /// What to look for in System Settings and why macOS warns, nil when the row's own name is enough.
    var hint: Phrase? {
        switch self {
        case .accessibility: nil
        case .deviceControl: Words.deviceControl
        case .protectionOverride: Words.protectionOverride
        }
    }
}

private enum Words {
    static let deviceControl = Phrase(
        "On this macOS, Accessibility is “Device Control and Data Access”, in Privacy & Security.",
        "En esta versión de macOS, Accesibilidad es «Device Control and Data Access», en Privacidad y seguridad.")
    static let protectionOverride = Phrase(
        "On this macOS, Accessibility is “System & App Protection Override”, in Privacy & Security. Add Airflow with + "
            + "if it is not listed, and allow all apps. macOS warns because this lets an app read and use the others: "
            + "Airflow does it to carry out what you ask.",
        "En esta versión de macOS, Accesibilidad es «System & App Protection Override», en Privacidad y seguridad. "
            + "Agregá Airflow con + si no está en la lista, y permití todas las apps. macOS avisa porque así una app "
            + "puede leer y usar las demás: Airflow lo hace para cumplir lo que pedís.")
}
