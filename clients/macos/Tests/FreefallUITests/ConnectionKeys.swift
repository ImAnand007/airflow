import Foundation
import FreefallProtocol
import FreefallUI
import Testing

@MainActor
@Suite struct ConnectionKeysTests {
    @Test func creatingTheServiceDoesNoIO() {
        let keychain = FakeKeychain()
        let preferences = FakePreferences()
        let validator = FakeValidator()
        let cli = FakeCLI()

        _ = AccountConnections(
            keychain: keychain,
            preferences: preferences,
            validator: validator,
            cli: cli
        )

        #expect(keychain.readLog.isEmpty)
        #expect(keychain.saveLog.isEmpty)
        #expect(preferences.accesses == 0)
        #expect(validator.calls.isEmpty)
        #expect(cli.calls.isEmpty)
    }

    @Test func missingKeysAndUnknownIdsReportTheirLocalState() async {
        let connections = makeConnections()

        #expect(await connections.status("key") == .missing)
        #expect(await connections.status("gemini") == .missing)
        #expect(await connections.status("vercel") == .missing)
        #expect(await connections.status("unknown") == .failed)
    }

    @Test func savingEachProviderUsesItsFreefallAccountAndStaysLocal() async throws {
        let keychain = FakeKeychain()
        let validator = FakeValidator()
        let connections = makeConnections(keychain: keychain, validator: validator)
        let expected = [
            ("key", "OPENROUTER_API_KEY"),
            ("gemini", "GEMINI_API_KEY"),
            ("vercel", "AI_GATEWAY_API_KEY"),
        ]

        for (id, account) in expected {
            try await connections.save("secret-\(id)", for: id)
            #expect(keychain.value(service: "freefall", account: account) == "secret-\(id)")
            #expect(await connections.status(id) == .unverified)
        }

        #expect(keychain.saveLog.allSatisfy { $0.service == "freefall" })
        #expect(validator.calls.isEmpty)
    }

    @Test func everyCloudVendorStoresItsKeyUnderItsKeyName() async throws {
        let keychain = FakeKeychain()
        let connections = makeConnections(keychain: keychain)
        let cloud = VendorRegistry.all.filter { !$0.isLocal }

        for vendor in cloud {
            try await connections.save("secret-\(vendor.account)", for: vendor.account)
            #expect(keychain.value(service: "freefall", account: vendor.keyEnv ?? "") == "secret-\(vendor.account)")
            #expect(await connections.status(vendor.account) == .unverified)
        }

        #expect(keychain.saveLog.count == cloud.count)
        #expect(keychain.saveLog.allSatisfy { $0.service == "freefall" })
    }

    @Test func localVendorsHaveNoKeychainConnection() {
        for vendor in VendorRegistry.all where vendor.isLocal {
            #expect(ConnectionID(rawValue: vendor.account) == nil)
        }
    }

    @Test func statusNeverValidatesAKeyOverTheNetwork() async throws {
        let keychain = FakeKeychain()
        let validator = FakeValidator()
        let connections = makeConnections(keychain: keychain, validator: validator)
        try await connections.save("sk-or-local", for: "key")
        validator.setOutcome(.invalid)

        #expect(await connections.status("key") == .unverified)
        #expect(validator.calls.isEmpty)
    }

    @Test func explicitValidationRunsBeforeSavingAndRecordsConnected() async throws {
        let keychain = FakeKeychain()
        let validator = FakeValidator(.valid)
        let connections = makeConnections(keychain: keychain, validator: validator)

        try await connections.save("sk-or-valid", for: "key", validate: true)

        #expect(validator.calls == [ValidationCall(connection: .key, key: "sk-or-valid")])
        #expect(keychain.value(service: "freefall", account: "OPENROUTER_API_KEY") == "sk-or-valid")
        #expect(await connections.status("key") == .connected)
    }

    @Test func validationOptInOnTheInstanceValidatesEverySave() async throws {
        let keychain = FakeKeychain()
        let validator = FakeValidator(.valid)
        let connections = makeConnections(keychain: keychain, validator: validator, validatesOnSave: true)

        try await connections.save("AIza-valid", for: "gemini")

        #expect(validator.calls.count == 1)
        #expect(await connections.status("gemini") == .connected)
    }

    @Test func invalidValidationRefusesToSaveAndKeepsThePreviousKey() async throws {
        let keychain = FakeKeychain()
        let validator = FakeValidator(.valid)
        let connections = makeConnections(keychain: keychain, validator: validator)
        try await connections.save("sk-or-old", for: "key", validate: true)
        validator.setOutcome(.invalid)

        await expectConnectionError(.invalidKey) {
            try await connections.save("sk-or-new", for: "key", validate: true)
        }

        #expect(keychain.value(service: "freefall", account: "OPENROUTER_API_KEY") == "sk-or-old")
        #expect(await connections.status("key") == .connected)
    }

    @Test func failedValidationRefusesToSave() async {
        let keychain = FakeKeychain()
        let validator = FakeValidator(.failed)
        let connections = makeConnections(keychain: keychain, validator: validator)

        await expectConnectionError(.validationFailed) {
            try await connections.save("sk-or-new", for: "key", validate: true)
        }

        #expect(keychain.value(service: "freefall", account: "OPENROUTER_API_KEY") == nil)
        #expect(await connections.status("key") == .missing)
    }

    @Test func quotaValidationStillSavesTheAuthenticatedKey() async throws {
        let keychain = FakeKeychain()
        let validator = FakeValidator(.quota)
        let connections = makeConnections(keychain: keychain, validator: validator)

        try await connections.save("vck-quota", for: "vercel", validate: true)

        #expect(keychain.value(service: "freefall", account: "AI_GATEWAY_API_KEY") == "vck-quota")
        #expect(await connections.status("vercel") == .quota)
    }

    @Test func malformedKeysAreRejectedWithoutTouchingTheKeychain() async {
        let keychain = FakeKeychain()
        let validator = FakeValidator()
        let connections = makeConnections(keychain: keychain, validator: validator)

        for key in ["", "   ", "has space", "line\nbreak", "tab\tkey"] {
            await expectConnectionError(.invalidKey) {
                try await connections.save(key, for: "key", validate: true)
            }
        }

        #expect(keychain.saveLog.isEmpty)
        #expect(validator.calls.isEmpty)
    }

    @Test func keychainWriteFailureIsReportedWithoutStoringVerification() async {
        let keychain = FakeKeychain()
        keychain.setSaveError(.keychainFailure)
        let connections = makeConnections(keychain: keychain)

        await expectConnectionError(.keychainFailure) {
            try await connections.save("sk-or-key", for: "key")
        }

        #expect(await connections.status("key") == .missing)
    }

    @Test func legacyCheKeysAreReadWithoutBeingCopiedOrDeleted() async throws {
        let legacy = KeychainQuery(service: "che", account: "OPENROUTER_API_KEY")
        let keychain = FakeKeychain(items: [legacy: "sk-or-legacy"])
        let validator = FakeValidator()
        let connections = makeConnections(keychain: keychain, validator: validator)

        #expect(await connections.status("key") == .unverified)
        #expect(keychain.value(service: "che", account: "OPENROUTER_API_KEY") == "sk-or-legacy")
        #expect(keychain.saveLog.isEmpty)

        try await connections.disconnect("key")

        #expect(keychain.deleteLog == [KeychainQuery(service: "freefall", account: "OPENROUTER_API_KEY")])
        #expect(keychain.value(service: "che", account: "OPENROUTER_API_KEY") == "sk-or-legacy")
        #expect(await connections.status("key") == .unverified)
        #expect(validator.calls.isEmpty)
    }

    @Test func disconnectDeletesOnlyFreefallAndClearsVerification() async throws {
        let keychain = FakeKeychain()
        let connections = makeConnections(keychain: keychain, validator: FakeValidator(.valid))
        try await connections.save("sk-or-key", for: "key", validate: true)
        #expect(await connections.status("key") == .connected)

        try await connections.disconnect("key")

        #expect(keychain.value(service: "freefall", account: "OPENROUTER_API_KEY") == nil)
        #expect(keychain.deleteLog == [KeychainQuery(service: "freefall", account: "OPENROUTER_API_KEY")])
        #expect(await connections.status("key") == .missing)
    }

    @Test func disconnectFailureIsReportedAndLeavesTheKeyPresent() async throws {
        let keychain = FakeKeychain()
        let connections = makeConnections(keychain: keychain)
        try await connections.save("sk-or-key", for: "key")
        keychain.setDeleteError(.keychainFailure)

        await expectConnectionError(.keychainFailure) {
            try await connections.disconnect("key")
        }

        #expect(await connections.status("key") == .unverified)
    }

    @Test func unknownConnectionsAndCLIKeysAreRefused() async {
        let connections = makeConnections()

        await expectConnectionError(.unknownConnection) {
            try await connections.save("sk-or-key", for: "unknown")
        }
        await expectConnectionError(.unsupportedOperation) {
            try await connections.save("sk-or-key", for: "claude")
        }
        await expectConnectionError(.unknownConnection) {
            try await connections.disconnect("unknown")
        }
    }

    private func makeConnections(
        keychain: FakeKeychain = FakeKeychain(),
        validator: FakeValidator = FakeValidator(),
        validatesOnSave: Bool = false
    ) -> AccountConnections {
        AccountConnections(
            keychain: keychain,
            preferences: FakePreferences(),
            validator: validator,
            cli: FakeCLI(),
            validatesOnSave: validatesOnSave
        )
    }
}
