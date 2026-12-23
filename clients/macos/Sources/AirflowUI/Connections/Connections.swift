import Foundation

@MainActor
package final class AccountConnections {
    private let keychain: any KeychainStore
    private let preferences: any ConnectionPreferences
    private let validator: any KeyValidating
    private let cli: any CLIConnections
    package var validatesKeysOnSave: Bool

    package init(
        keychain: any KeychainStore = SecurityKeychain(),
        preferences: any ConnectionPreferences = UserDefaultsConnectionPreferences(),
        session: URLSession = URLSession(configuration: .ephemeral),
        validator: (any KeyValidating)? = nil,
        cli: any CLIConnections = NativeCLIConnections(),
        validatesOnSave: Bool = false
    ) {
        self.keychain = keychain
        self.preferences = preferences
        self.validator = validator ?? MetadataKeyValidator(session: session)
        self.cli = cli
        validatesKeysOnSave = validatesOnSave
    }

    /// Displays explicit Airflow bindings without reading passwords or running login tools.
    package func summary(_ id: String) -> ConnectionState {
        guard let connection = ConnectionID(rawValue: id) else { return .failed }
        guard connection.keychainAccount != nil else {
            return preferences.bool(forKey: bindingKey(connection)) == true ? .connected : .unverified
        }
        guard preferences.bool(forKey: savedKey(connection)) == true else { return .missing }
        return cachedVerification(connection)
    }

    /// Reads the local connection state without making a network request.
    package func status(_ id: String) async -> ConnectionState {
        guard let connection = ConnectionID(rawValue: id) else { return .failed }

        if let account = connection.keychainAccount {
            return status(forAPIKey: connection, account: account)
        }

        return await status(forCLI: connection)
    }

    /// Saves an API key, validating it first only when this instance opted into validation.
    @discardableResult
    package func save(_ key: String, for id: String) async throws -> ConnectionState {
        try await save(key, for: id, validate: validatesKeysOnSave)
    }

    /// Saves an API key, optionally validating it against provider metadata before storing it.
    @discardableResult
    package func save(_ key: String, for id: String, validate: Bool) async throws -> ConnectionState {
        guard let connection = ConnectionID(rawValue: id) else { throw ConnectionError.unknownConnection }
        guard let account = connection.keychainAccount else { throw ConnectionError.unsupportedOperation }

        let trimmed = key.trimmingCharacters(in: .whitespacesAndNewlines)
        guard isValidKey(trimmed) else { throw ConnectionError.invalidKey }

        try Task.checkCancellation()
        let verification = try await verificationState(for: trimmed, connection: connection, validate: validate)
        try Task.checkCancellation()

        do {
            try keychain.save(service: KeychainServices.current, account: account, value: trimmed)
        } catch {
            throw ConnectionError.keychainFailure
        }

        preferences.setString(verification.rawValue, forKey: verificationKey(connection))
        preferences.setBool(true, forKey: savedKey(connection))
        return verification
    }

    /// Verify a stored key only on explicit request and retain the result without copying the credential.
    package func verify(_ id: String) async throws -> ConnectionState {
        guard let connection = ConnectionID(rawValue: id), let account = connection.keychainAccount,
              let key = keychain.read(service: KeychainServices.current, account: account),
              isValidKey(key) else { throw ConnectionError.invalidKey }

        let state = try await verificationState(for: key, connection: connection, validate: true)
        try Task.checkCancellation()
        preferences.setBool(true, forKey: savedKey(connection))
        preferences.setString(state.rawValue, forKey: verificationKey(connection))
        return state
    }

    /// Removes only Airflow's own binding: the current keychain entry or the local CLI connection.
    package func disconnect(_ id: String) async throws {
        guard let connection = ConnectionID(rawValue: id) else { throw ConnectionError.unknownConnection }

        if let account = connection.keychainAccount {
            do {
                try keychain.delete(service: KeychainServices.current, account: account)
            } catch {
                throw ConnectionError.keychainFailure
            }
            preferences.setBool(nil, forKey: savedKey(connection))
            preferences.setString(nil, forKey: verificationKey(connection))
            return
        }

        preferences.setBool(false, forKey: bindingKey(connection))
    }

    /// Bind an already authenticated subscription only after the user chooses it.
    package func useSession(_ id: String) async throws -> ConnectionState {
        guard let connection = ConnectionID(rawValue: id), connection.keychainAccount == nil else {
            throw ConnectionError.unsupportedOperation
        }
        let state = await status(forCLI: connection)
        try Task.checkCancellation()
        preferences.setBool(state == .connected ? true : nil, forKey: bindingKey(connection))
        return state
    }

    /// Runs the official CLI login flow for a subscription connection and binds it locally.
    package func login(_ id: String) async throws {
        guard let connection = ConnectionID(rawValue: id) else { throw ConnectionError.unknownConnection }
        guard connection == .claude || connection == .chatgpt else { throw ConnectionError.unsupportedOperation }
        guard cli.isInstalled(connection) else { throw ConnectionError.notInstalled }

        do {
            try await cli.login(connection)
        } catch let error as CancellationError {
            throw error
        } catch let error as ConnectionError {
            throw error
        } catch {
            throw ConnectionError.loginFailed
        }

        try Task.checkCancellation()
        let state = await cli.probe(connection)
        try Task.checkCancellation()

        switch state {
        case .connected:
            preferences.setBool(true, forKey: bindingKey(connection))
        case .missing:
            throw ConnectionError.notInstalled
        case .signedOut, .unverified:
            throw ConnectionError.notSignedIn
        case .invalid, .quota, .failed:
            throw ConnectionError.loginFailed
        }
    }

    private func status(forAPIKey connection: ConnectionID, account: String) -> ConnectionState {
        guard storedKey(account: account) != nil else { return .missing }
        return cachedVerification(connection)
    }

    private func cachedVerification(_ connection: ConnectionID) -> ConnectionState {
        guard let raw = preferences.string(forKey: verificationKey(connection)),
              let state = ConnectionState(rawValue: raw) else { return .unverified }

        switch state {
        case .connected, .quota, .unverified:
            return state
        case .missing, .signedOut, .invalid, .failed:
            return .unverified
        }
    }

    private func status(forCLI connection: ConnectionID) async -> ConnectionState {
        guard cli.isInstalled(connection) else { return .missing }
        if preferences.bool(forKey: bindingKey(connection)) == false { return .signedOut }

        return await cli.probe(connection)
    }

    private func verificationState(
        for key: String,
        connection: ConnectionID,
        validate: Bool
    ) async throws -> ConnectionState {
        guard validate else { return .unverified }

        switch await validator.validate(key, for: connection) {
        case .valid:
            return .connected
        case .quota:
            return .quota
        case .unchecked:
            return .unverified
        case .invalid:
            throw ConnectionError.invalidKey
        case .failed:
            throw ConnectionError.validationFailed
        }
    }

    private func storedKey(account: String) -> String? {
        if let current = keychain.read(service: KeychainServices.current, account: account) {
            return current
        }

        return keychain.read(service: KeychainServices.legacy, account: account)
    }

    private func isValidKey(_ key: String) -> Bool {
        guard !key.isEmpty, key.utf8.count <= 4096 else { return false }

        return key.unicodeScalars.allSatisfy { $0.isASCII && $0.value > 0x20 && $0.value < 0x7F }
    }

    private func savedKey(_ connection: ConnectionID) -> String {
        "connections.savedHere.\(connection.rawValue)"
    }

    private func verificationKey(_ connection: ConnectionID) -> String {
        "connections.verification.\(connection.rawValue)"
    }

    private func bindingKey(_ connection: ConnectionID) -> String {
        "connections.cli.\(connection.rawValue).binding"
    }
}
