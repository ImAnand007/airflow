import AirflowProtocol

/// How far what the planner reads goes.
enum PlannerReach {
    /// There is no planner, or it is a server of this Mac.
    case nowhere
    /// A subscription program, which takes text alone.
    case text
    case textAndPictures

    init(_ planner: Account) {
        let vendor = VendorRegistry.vendor(named: ProviderDirectory.accountName(of: planner.rawValue))

        self = switch planner {
        case .none: .nowhere
        case .claude, .chatgpt: .text
        default: vendor?.isLocal == true ? .nowhere : .textAndPictures
        }
    }
}

/// What leaves this Mac and what never does with the current settings, as the privacy page lists it.
struct PrivacyLines {
    let leaves: [Phrase]
    let stays: [Phrase]

    init(_ settings: AirflowProtocol.Settings?, planner: PlannerReach) {
        let isLive = (settings?.conversation ?? .off) != .off
        let looks = settings?.look ?? true
        let looksAlways = settings?.lookAlways ?? true

        var leaves = planner == .nowhere ? [] : [Text.request, Text.windowText]
        if planner == .textAndPictures && looks { leaves.append(looksAlways ? Text.pictureEvery : Text.pictureNeeded) }
        if isLive { leaves.append(Text.liveVoice) }
        if isLive && looks && looksAlways { leaves.append(Text.livePicture) }

        self.leaves = leaves.isEmpty ? [Text.nothingLeaves] : leaves
        stays = (isLive ? [] : [Text.staysVoice]) + [Text.staysPasswords, Text.staysData]
    }
}

private enum Text {
    static let request = Phrase("Your request, already in text.", "Tu pedido, ya en texto.")
    static let windowText = Phrase("The text and the controls of the window.",
                                   "El texto y los controles de la ventana.")
    static let pictureEvery = Phrase("A picture of the window on every turn.",
                                     "Una imagen de la ventana en cada turno.")
    static let pictureNeeded = Phrase("A picture of the window only when it is needed.",
                                      "Una imagen de la ventana solo cuando hace falta.")
    static let liveVoice = Phrase("In the live conversation, your voice and short answers about the screen.",
                                  "En la conversación en vivo, tu voz y respuestas cortas sobre la pantalla.")
    static let livePicture = Phrase("In the live conversation, a picture of the window when it changes.",
                                    "En la conversación en vivo, una imagen de la ventana cuando cambia.")
    static let nothingLeaves = Phrase("Nothing leaves this Mac.", "Nada sale de esta Mac.")
    static let staysVoice = Phrase("Your voice: I transcribe it on this Mac.",
                                   "Tu voz: la transcribo en esta Mac.")
    static let staysPasswords = Phrase("What is in password fields.", "Lo que hay en campos de contraseña.")
    static let staysData = Phrase("Your details and the request history.",
                                  "Tus datos y el historial de órdenes.")
}
