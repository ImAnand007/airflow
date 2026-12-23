import AirflowProtocol
import SwiftUI

struct ConnectionSheet: View {
    let strings: Strings
    let account: Account
    let connections: AccountConnections
    @State var state: ConnectionState
    let canUse: Bool
    let cancel: () -> Void
    var paste: () -> String? = { NSPasteboard.general.string(forType: .string) }
    let complete: (ConnectionState, Bool) -> Void
    @Environment(\.openURL) private var openURL
    @State private var key = ""
    @State private var grant: RouterCodeGrant?
    @State private var operation: Task<Void, Never>?
    @State private var message: IntelligenceLabel?
    @State private var confirmRemoval = false
    private var id: String { account.rawValue }
    private var stored: Bool { state == .connected || state == .quota || (account.requiresKey && state == .unverified) }

    var body: some View {
        VStack(alignment: .leading, spacing: Design.Space.group) {
            HStack {
                if account.logoName != nil { ProviderLogo(account: account) }
                Text(strings.name(account)).figtree(Design.TypeSize.tab, .semibold)
                Spacer()
                Button(action: close) { Image(systemName: "xmark.circle.fill").font(.title2) }
                    .buttonStyle(.plain).foregroundStyle(.secondary)
                    .accessibilityLabel(strings.intelligence(.close))
            }
            ScrollView {
                VStack(alignment: .leading, spacing: Design.Space.group) {
                    Text(strings.intelligence(account.requiresKey ? .consent : .textConsent))
                    Text(strings.intelligence(account.requiresKey ? .credits : .loginNote)).foregroundStyle(.secondary)
                    if account.requiresKey && !account.canCheckKey {
                        Text(strings.intelligence(.uncheckedNote)).foregroundStyle(.secondary)
                    }
                    Divider()
                    if operation != nil {
                        ProgressView(strings.intelligence(.checking)).controlSize(.small)
                    } else if account.requiresKey {
                        enterKey
                        if stored && grant == nil { saved }
                    } else if stored {
                        saved
                    } else {
                        signIn
                    }
                }
                .frame(maxWidth: .infinity, alignment: .leading)
                .padding(.trailing, Design.Space.compact)
            }
            if let message { Text(strings.intelligence(message)).foregroundStyle(.orange) }
            Divider()
            Button(strings.intelligence(.cancel), action: close).keyboardShortcut(.cancelAction)
        }
        .figtree(Design.TypeSize.body).padding(Design.Space.top).frame(width: 485, height: 440)
        .onAppear { if !account.requiresKey { checkSession() } }
        .onDisappear { clear() }
        .confirmationDialog(strings.intelligence(.disconnect), isPresented: $confirmRemoval) {
            Button(strings.intelligence(.disconnect), role: .destructive) {
                run {
                    try await connections.disconnect(id)
                    try Task.checkCancellation()
                    complete(account.requiresKey ? .missing : .signedOut, false)
                }
            }
        }
    }

    private func clear() {
        operation?.cancel()
        key = ""
        grant = nil
    }

    private func close() {
        clear()
        cancel()
    }

    @ViewBuilder private var saved: some View {
        Text(strings.connection(state, account: account)).foregroundStyle(.secondary)
        HStack {
            Button(strings.intelligence(state == .quota ? .recheck : .use)) {
                run {
                    let result = account.requiresKey ? try await connections.verify(id) : try await connections.useSession(id)
                    try finish(result)
                }
            }
            .disabled(!canUse || !key.isEmpty)
            Button(strings.intelligence(.disconnect), role: .destructive) { confirmRemoval = true }
        }
    }

    @ViewBuilder private var enterKey: some View {
        if grant != nil { Text(strings.intelligence(.codeHint)) }
        HStack {
            SecureField(strings.intelligence(grant != nil ? .code : stored ? .replace : .key), text: $key)
                .textFieldStyle(.roundedBorder)
            Button(strings.intelligence(.paste)) {
                if let pasted = paste() { key = pasted.trimmingCharacters(in: .whitespacesAndNewlines) }
            }
        }
        HStack {
            if grant != nil {
                Button(strings.intelligence(.back)) { resetEntry() }
            } else if let resource = account.resource {
                Link(strings.intelligence(.getKey), destination: resource)
            }
            Spacer()
            Button(strings.intelligence(account.canCheckKey ? .verify : .saveAndUse)) { run { try await store() } }
                .buttonStyle(Press(primary: true, height: Design.compactButton))
                .disabled(!canUse || key.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
        }
        if account == .key {
            Button(strings.intelligence(.continueLogin)) {
                do {
                    let next = try RouterCodeGrant()
                    resetEntry()
                    grant = next
                    openURL(next.url)
                } catch { message = .codeError }
            }
        }
    }

    private func resetEntry() {
        grant = nil
        key = ""
        message = nil
    }

    @ViewBuilder private var signIn: some View {
        if message == nil { Text(account.program + " · " + strings.connection(state, account: account)) }
        if state == .failed { Text(strings.intelligence(.retryLogin)).foregroundStyle(.secondary) }
        if state != .missing {
            Button(strings.intelligence(.continueLogin)) {
                run {
                    try await connections.login(id)
                    try finish(.connected)
                }
            }.buttonStyle(Press(primary: true))
        }
        HStack {
            Button(strings.intelligence(.recheck), action: checkSession)
            if let url = account.resource { Link(strings.intelligence(.guide), destination: url) }
        }
    }

    private func checkSession() {
        run {
            let result = await connections.status(id)
            try Task.checkCancellation()
            state = result
        }
    }

    private func finish(_ result: ConnectionState) throws {
        try Task.checkCancellation()
        state = result
        if result == .connected || (result == .unverified && !account.canCheckKey) { complete(result, true) }
    }

    private func store() async throws {
        let credential: String
        if let grant {
            defer { resetEntry() }
            credential = try await grant.redeem(key)
        } else {
            credential = key
        }
        try Task.checkCancellation()
        let result = try await connections.save(credential, for: id)
        resetEntry()
        try finish(result)
    }

    private func run(_ action: @escaping @MainActor () async throws -> Void) {
        guard operation == nil else { return }
        message = nil
        operation = Task {
            defer { operation = nil }
            do {
                try Task.checkCancellation()
                try await action()
            }
            catch is CancellationError { message = nil }
            catch is RouterAuthorizationError { message = .codeError }
            catch ConnectionError.invalidKey {
                resetEntry()
                message = .invalid
            }
            catch ConnectionError.keychainFailure { message = .keychainError }
            catch { message = .failed }
        }
    }
}
