import Foundation

/// Application menu labels.
public enum MenuLabel: Sendable {
    case about, hide, edit, cut, copy, paste, selectAll, window, minimize, close

    fileprivate var translations: (en: String, es: String) {
        switch self {
        case .about:
            ("\(Copy.about.translations.en) \(Design.brand)", "\(Copy.about.translations.es) \(Design.brand)")
        case .hide: ("Hide \(Design.brand)", "Ocultar \(Design.brand)")
        case .edit: ("Edit", "Editar")
        case .cut: ("Cut", "Cortar")
        case .copy: ("Copy", "Copiar")
        case .paste: IntelligenceLabel.paste.translations
        case .selectAll: ("Select All", "Seleccionar todo")
        case .window: ("Window", "Ventana")
        case .minimize: ("Minimize", "Minimizar")
        case .close: IntelligenceLabel.close.translations
        }
    }
}

extension Strings {
    /// Chooses the localized application menu label.
    public func menu(_ label: MenuLabel) -> String {
        let pair = label.translations
        return spanish ? pair.es : pair.en
    }
}
