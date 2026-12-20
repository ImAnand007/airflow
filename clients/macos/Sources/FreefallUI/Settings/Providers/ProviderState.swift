/// The state one provider tile shows, drawn as the design's pill.
enum ProviderState {
    case inUse, connected, keyStored, detected, noKey, signIn, notOpen, configure

    /// The design's wording for the state.
    func text(_ strings: Strings) -> String {
        switch self {
        case .inUse: strings(Words.inUse)
        case .connected: strings.intelligence(.connected)
        case .keyStored: strings.intelligence(.vendorReady)
        case .detected: strings(Words.detected)
        case .noKey: strings.intelligence(.vendorUnusable)
        case .signIn: strings.intelligence(.signedOut)
        case .notOpen: strings(Words.notOpen)
        case .configure: strings(Words.configure)
        }
    }

    /// The design's tone for the state.
    var tone: StatusPill.Tone {
        switch self {
        case .inUse: .accent
        case .connected, .keyStored, .detected: .good
        case .noKey, .signIn, .notOpen, .configure: .neutral
        }
    }
}

private enum Words {
    static let inUse = Phrase("In use", "En uso")
    static let detected = Phrase("Detected", "Detectado")
    static let notOpen = Phrase("Not running", "No está abierto")
    static let configure = Phrase("Set up", "Configurar")
}
