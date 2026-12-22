/// The state one provider tile shows, drawn as the design's pill.
enum ProviderState: Equatable {
    case inUse, connected, keyStored, chooseModel, noKey, signIn, notOpen, configure

    /// The design's wording for the state.
    func text(_ strings: Strings) -> String {
        switch self {
        case .inUse: strings(Words.inUse)
        case .connected: strings.intelligence(.connected)
        case .keyStored: strings.intelligence(.vendorReady)
        case .chooseModel: strings(Words.chooseModel)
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
        case .connected, .keyStored: .good
        case .chooseModel, .noKey, .signIn, .notOpen, .configure: .neutral
        }
    }
}

private enum Words {
    static let inUse = Phrase("In use", "En uso")
    static let chooseModel = Phrase("Choose model", "Elegir modelo")
    static let notOpen = Phrase("Not running", "No está abierto")
    static let configure = Phrase("Set up", "Configurar")
}
