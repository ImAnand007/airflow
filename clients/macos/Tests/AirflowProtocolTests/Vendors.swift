@testable import AirflowProtocol
import Foundation
import Testing

private struct DeclaredVendor: Equatable {
    let account: String
    let keyEnv: String?
    let isLocal: Bool
    let defaultModel: String?
}

private func registryFile() throws -> [String] {
    let root = URL(filePath: #filePath).deletingLastPathComponent().appending(path: "../../../..")
    let contents = try String(contentsOf: root.appending(path: "data/providers.yaml"), encoding: .utf8)

    return contents.split(separator: "\n", omittingEmptySubsequences: false).map(String.init)
}

private func declaredRows(_ lines: [String]) -> [(String, [String: String])] {
    guard let start = lines.firstIndex(of: "providers:") else { return [] }

    var rows: [(String, [String: String])] = []

    for line in lines[(start + 1)...] {
        if line.isEmpty || line.hasPrefix("#") { continue }
        guard line.hasPrefix(" ") else { break }

        if !line.hasPrefix("    "), line.hasSuffix(":") {
            rows.append((String(line.dropFirst(2).dropLast()), [:]))
            continue
        }
        guard !rows.isEmpty, let separator = line.firstIndex(of: ":") else { continue }

        let field = line[line.startIndex..<separator].trimmingCharacters(in: .whitespaces)
        let value = line[line.index(after: separator)...].trimmingCharacters(in: .whitespaces)
        rows[rows.count - 1].1[field] = value
    }

    return rows
}

private func declaredVendors() throws -> [String: DeclaredVendor] {
    var vendors: [String: DeclaredVendor] = [:]

    for (name, fields) in declaredRows(try registryFile()) {
        let keyEnv = fields["key_env"]

        vendors[name] = DeclaredVendor(
            account: fields["account"] ?? name,
            keyEnv: keyEnv == "null" ? nil : keyEnv,
            isLocal: fields["cloud"] == "false",
            defaultModel: fields["default_model"].flatMap { $0 == "\"\"" ? nil : $0 })
    }

    return vendors
}

@Suite struct VendorParityTests {
    @Test func vendorTableMatchesTheDeclaredRegistry() throws {
        let declared = try declaredVendors()
        let table = VendorRegistry.all

        #expect(!declared.isEmpty)
        #expect(table.count == declared.count)
        #expect(Set(table.map(\.name)) == Set(declared.keys))

        for vendor in table {
            let row = try #require(declared[vendor.name])
            #expect(vendor.account == row.account)
            #expect(vendor.keyEnv == row.keyEnv)
            #expect(vendor.isLocal == row.isLocal)
            if let model = vendor.defaultModel { #expect(model == row.defaultModel) }
        }
    }

    @Test func everyVendorHasItsOwnProductLabel() {
        let labels = VendorRegistry.all.map(\.label)

        #expect(labels.allSatisfy { !$0.isEmpty })
        #expect(Set(labels).count == labels.count)
    }

    @Test func aVendorIsFoundByNameOrByAccount() {
        #expect(VendorRegistry.vendor(named: "openrouter")?.account == "key")
        #expect(VendorRegistry.vendor(named: "key")?.label == "OpenRouter")
        #expect(VendorRegistry.vendor(named: "claude") == nil)
    }

    @Test func everyDeclaredVendorIsAKnownAccountAndSpec() {
        for vendor in VendorRegistry.all {
            #expect(Account(vendor.account).isValidWireAccount)
            #expect(Account(vendor.name).isValidWireAccount)
            #expect(Account(vendor.account + ":some-model").isValidWireAccount)
            #expect(Account.allCases.contains(Account(vendor.account)))
        }
    }

    @Test func vendorModelSpecsRejectAnUnknownVendorOrModel() {
        #expect(Account("groq:llama-3.3-70b-versatile").isValidWireAccount)
        #expect(Account("key:deepseek/deepseek-v4.1-flash-1214:nitro").isValidWireAccount)

        for value in ["bogus:model", "openrouter:", "key: model", "key:model\n", ":model"] {
            #expect(!Account(value).isValidWireAccount)
        }
    }
}
