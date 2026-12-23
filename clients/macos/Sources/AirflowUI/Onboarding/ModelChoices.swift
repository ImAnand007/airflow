import AirflowProtocol
import SwiftUI

private enum Words {
    static let gateway = Phrase("Sign in with your browser. Quick models that see the screen, paid by use.",
                                "Entrás con el navegador. Modelos rápidos que ven la pantalla, pagás por uso.")
    static let other = Phrase("Another account", "Otra cuenta")
    static let otherPurpose = Phrase("A key of Claude, GPT, Gemini and others, or your ChatGPT or Claude plan.",
                                     "Una clave de Claude, GPT, Gemini u otros, o tu plan de ChatGPT o Claude.")
    static let local = Phrase("Only on this Mac", "Solo en esta Mac")
    static let localPurpose = Phrase("Everyday commands, with nothing sent to a model. No long tasks.",
                                     "Las órdenes de todos los días, sin mandar nada a un modelo. Sin tareas largas.")
    static let choose = Phrase("Choose", "Elegir")
    static let inUse = Phrase("In use", "En uso")
}

/// Which of the guide's three ways to plan is in use.
enum ModelChoice: Equatable {
    case gateway, other, local

    init(planner: Account) {
        self = switch planner {
        case .none, .auto: .local
        case _ where ProviderDecision.isActive(.key, selectedPlanner: planner): .gateway
        default: .other
        }
    }
}

/// The last page of the guide: connect a model now, choose another account or stay on this Mac.
struct ModelChoices: View {
    let guide: Guide
    @State private var isConnecting = false
    @State private var connections = AccountConnections(validatesOnSave: true)
    @Environment(\.colorScheme) private var scheme
    private var strings: Strings { guide.strings }
    private var choice: ModelChoice { ModelChoice(planner: guide.selectedPlanner) }

    var body: some View {
        VStack(spacing: Design.Space.brand) {
            StageRow(title: strings.name(Account.key), purpose: strings(Words.gateway)) {
                ProviderLogo(account: .key, size: Metrics.logo)
            } trailing: {
                control(.gateway, strings.intelligence(.connect)) { isConnecting = true }
            }
            StageRow(title: strings(Words.other), purpose: strings(Words.otherPurpose)) {
                symbol("key")
            } trailing: {
                control(.other, strings(Words.choose), action: guide.openProviders)
            }
            StageRow(title: strings(Words.local), purpose: strings(Words.localPurpose)) {
                symbol("laptopcomputer")
            } trailing: {
                control(.local, strings(Words.choose)) { Task { await guide.select(Changes(\.account, Account.none)) } }
            }
        }
        .frame(width: Design.stageCardWidth)
        .sheet(isPresented: $isConnecting) { sheet }
    }

    private var palette: Palette { Palette(scheme) }

    private func symbol(_ name: String) -> some View {
        Image(systemName: name).font(.system(size: Metrics.symbol)).foregroundStyle(palette.muted)
            .frame(width: Metrics.logo, height: Metrics.logo).accessibilityHidden(true)
    }

    @ViewBuilder private func control(_ option: ModelChoice, _ title: String, action: @escaping () -> Void) -> some View {
        if choice == option {
            Text(strings(Words.inUse)).figtree(Design.TypeSize.detail, .semibold).foregroundStyle(palette.success)
        } else {
            Button(title, action: action).buttonStyle(StageButton()).fixedSize().disabled(guide.isCoreLost)
        }
    }

    private var sheet: some View {
        ConnectionSheet(strings: strings, account: .key, connections: connections,
                        state: connections.summary(Account.key.rawValue), canUse: !guide.isCoreLost,
                        cancel: { isConnecting = false }, complete: { _, use in
            isConnecting = false
            guide.setVendorUsability(use, for: .key)
            guard use else { return }
            var changes = Changes(\.account, Account.key)
            changes.cloud = .auto
            Task { await guide.select(changes) }
        })
    }
}

private enum Metrics {
    static let logo: CGFloat = 20
    static let symbol: CGFloat = 14
}
