import Foundation
import FreefallCore
import FreefallSetup
import Testing

@testable import Freefall

private let modelLookupVariables = [
    "FREEFALL_MODELS_OFFLINE",
    "HF_HUB_OFFLINE",
    "TRANSFORMERS_OFFLINE",
    "HF_HUB_DISABLE_TELEMETRY",
]

private let home = URL(filePath: "/home")

private let bundledPayload = Source.payload(URL(filePath: "/payload"), release: "0.2.0")

@Test func bundledPayloadForcesLocalModelLookupEvenWhenInheritedOff() {
    for value in ["0", "false", "no", "off", "default", " 0 ", ""] {
        let inherited = Dictionary(uniqueKeysWithValues: modelLookupVariables.map { ($0, value) })

        let child = bundledPayload.coreEnvironment(inherited, home: home)

        for name in modelLookupVariables {
            #expect(child[name] == "1")
        }
    }
}

@Test func bundledPayloadForcesLocalModelLookupWhenVariablesAreMissing() {
    let child = bundledPayload.coreEnvironment([:], home: home)

    for name in modelLookupVariables {
        #expect(child[name] == "1")
    }
}

@Test func bundledPayloadKeepsCloudConsentAndStripsProviderSecrets() {
    let inherited = [
        "FREEFALL_CLOUD": "0", "CHE_CLOUD": "off", "FREEFALL_LOOK": "0",
        "FREEFALL_MODELS_OFFLINE": "0", "FREEFALL_BRAIN": "openrouter",
        "OPENROUTER_API_KEY": "fake-openrouter-key", "GEMINI_API_KEY": "fake-gemini-key",
        "KEEP_ME": "yes",
    ]

    let child = bundledPayload.coreEnvironment(inherited, home: home)

    #expect(child["FREEFALL_CLOUD"] == "0")
    #expect(child["CHE_CLOUD"] == "off")
    #expect(child["FREEFALL_LOOK"] == "0")
    #expect(child["FREEFALL_BRAIN"] == nil)
    #expect(child["OPENROUTER_API_KEY"] == nil)
    #expect(child["GEMINI_API_KEY"] == nil)
    #expect(child["KEEP_ME"] == "yes")
    #expect(child["FREEFALL_MODELS_OFFLINE"] == "1")
}

@Test func nonPayloadSourcesLeaveModelLookupEnvironmentUnchanged() {
    let sources: [Source] = [
        .development,
        .folder(URL(string: "https://setup.example/release")!),
        .invalid,
    ]
    let inherited = ["FREEFALL_MODELS_OFFLINE": "0", "HF_HUB_OFFLINE": "0",
                     "TRANSFORMERS_OFFLINE": "0", "HF_HUB_DISABLE_TELEMETRY": "0"]

    for source in sources {
        #expect(!source.isBundledPayload)
        let child = source.coreEnvironment(inherited, home: home)
        for (name, value) in inherited {
            #expect(child[name] == value)
        }
        let empty = source.coreEnvironment([:], home: home)
        for name in modelLookupVariables {
            #expect(empty[name] == nil)
        }
    }
}

@MainActor @Test func payloadEnvironmentComesFromTheActualSetupSource() {
    let root = URL(filePath: "/unused")
    let payload = Setup(source: bundledPayload, root: root)
    let online = Setup(source: .folder(URL(string: "https://setup.example/release")!), root: root)
    let development = Setup(source: .development, root: root)
    let invalid = Setup(source: .invalid, root: root)
    let inherited = ["HF_HUB_OFFLINE": "0"]

    #expect(payload.source.coreEnvironment(inherited, home: home)["HF_HUB_OFFLINE"] == "1")
    for setup in [online, development, invalid] {
        #expect(setup.source.coreEnvironment(inherited, home: home)["HF_HUB_OFFLINE"] == "0")
    }
}

@Test func bundledPayloadLookupChecksInstalledCoreBeforeLegacyDirectories() throws {
    let support = CoreLocator.support(home)
    let intended = support.appending(path: "core")
    let legacy = support.appending(path: "runtime/freefall")

    let launch = try CoreLocator.locateProduction(environment: [:], home: home) { candidate in
        if candidate.directory.path == intended.path {
            return candidate.executable.path.hasSuffix("venv/bin/python")
        }
        return candidate.directory.path == legacy.path && candidate.executable.path.hasSuffix("bin/python3")
    }

    #expect(launch.directory.path == intended.path)
    #expect(launch.executable.path == support.appending(path: "runtime/venv/bin/python").path)
}

@Test func bundledPayloadLookupPrefersInstalledCoreOverLegacyInstallAndOverrides() throws {
    let support = CoreLocator.support(home)
    let environment = ["FREEFALL_CORE_DIR": "/checkout", "FREEFALL_CORE_PYTHON": "/checkout/python"]

    let launch = try CoreLocator.locateProduction(environment: environment, home: home) { _ in true }

    #expect(launch.directory.path == support.appending(path: "core").path)
    #expect(launch.executable.path == support.appending(path: "runtime/bin/python3").path)
}
