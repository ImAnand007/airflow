@testable import FreefallSetup
import Foundation
import Testing

private struct OfflineSpaceFixture {
    struct Item {
        let id: String
        let bytes: Int64
        var required = true
    }

    let root: URL
    let payload: URL
    let install: URL
    let release = "1.0.0"

    init(items: [Item]) throws {
        root = FileManager.default.temporaryDirectory.appending(path: UUID().uuidString)
        payload = root.appending(path: "Payload")
        install = root.appending(path: "Support")
        try FileManager.default.createDirectory(at: payload, withIntermediateDirectories: true)

        let digest = String(repeating: "a", count: 64)
        let entries = items.map { item in
            let name = item.id.replacingOccurrences(of: "/", with: "-") + ".tar.xz"
            return """
            {"id":"\(item.id)","kind":"archive","url":"\(name)",
            "bytes":\(item.bytes),"sha256":"\(digest)",
            "unpack_to":"\(item.id)","required":\(item.required),
            "title":{"en":"Test","es":"Prueba"}}
            """
        }
        let document = #"{"version":1,"release":"\#(release)","items":[\#(entries.joined(separator: ","))]}"#
        try Data(document.utf8).write(to: payload.appending(path: "manifest.json"))
    }

    func writeSizes(_ values: [String: Int64]) throws {
        let entries = values.map { #""\#($0.key)":\#($0.value)"# }
        try writeRawSizes("{" + entries.joined(separator: ",") + "}")
    }

    func writeRawSizes(_ text: String) throws {
        try Data(text.utf8).write(to: payload.appending(path: "sizes.json"))
    }

    func remove() {
        try? FileManager.default.removeItem(at: root)
    }
}

private func standardOfflineItems() -> [OfflineSpaceFixture.Item] {
    [
        .init(id: "runtime", bytes: 100),
        .init(id: "core", bytes: 200),
        .init(id: "models/selector", bytes: 300),
        .init(id: "models/prefilter", bytes: 400),
        .init(id: "models/stt", bytes: 500),
    ]
}

private func standardSizes() -> [String: Int64] {
    [
        "runtime": 1000,
        "core": 2000,
        "models/selector": 3000,
        "models/prefilter": 4000,
        "models/stt": 5000,
    ]
}

private func sizesObject(_ entries: [(String, String)]) -> String {
    "{" + entries.map { "\"\($0.0)\":\($0.1)" }.joined(separator: ",") + "}"
}

private func standardSizeEntries() -> [(String, String)] {
    standardSizes().map { ($0.key, String($0.value)) }
}

private func expectOfflineIssue(_ expected: SetupIssue,
                                performing operation: () async throws -> Void) async {
    do {
        try await operation()
        Issue.record("Expected \(expected)")
    } catch {
        #expect(error as? SetupIssue == expected)
    }
}

@Suite(.serialized) struct OfflineSpace {
    @Test func readerLoadsSizesForEveryUnpackedItem() async throws {
        let fixture = try OfflineSpaceFixture(items: standardOfflineItems())
        defer { fixture.remove() }
        try fixture.writeSizes(standardSizes())
        let reader = PayloadReader(folder: fixture.payload, release: fixture.release)

        let sizes = try await reader.unpackedSizes()

        #expect(sizes == standardSizes())
    }

    @Test func missingSizesFileKeepsOlderPayloadsCompatible() async throws {
        let fixture = try OfflineSpaceFixture(items: standardOfflineItems())
        defer { fixture.remove() }
        let reader = PayloadReader(folder: fixture.payload, release: fixture.release)

        #expect(try await reader.unpackedSizes() == nil)
    }

    @Test func malformedSizesDocumentsFailClosed() async throws {
        let fixture = try OfflineSpaceFixture(items: standardOfflineItems())
        defer { fixture.remove() }
        let reader = PayloadReader(folder: fixture.payload, release: fixture.release)
        let valid = standardSizeEntries()
        let replaced: (String) -> [(String, String)] = { value in
            valid.map { $0.0 == "runtime" ? ($0.0, value) : $0 }
        }
        let cases = [
            "",
            "[]",
            "{}",
            sizesObject(Array(valid.dropLast())),
            sizesObject(valid + [("models/extra", "1")]),
            sizesObject(valid + [("runtime", "1")]),
            sizesObject(replaced("-1")),
            sizesObject(replaced("0")),
            sizesObject(replaced("4294967297")),
            sizesObject(replaced("1.0")),
            sizesObject(replaced("true")),
            sizesObject(replaced("01")),
            sizesObject(replaced("999999999999999999999999")),
            sizesObject(valid) + "x",
        ]

        for document in cases {
            try fixture.writeRawSizes(document)
            await expectOfflineIssue(.manifest) {
                _ = try await reader.unpackedSizes()
            }
        }
    }

    @Test func readerBoundsSizesFileAndAcceptsFourGiB() async throws {
        let fixture = try OfflineSpaceFixture(items: standardOfflineItems())
        defer { fixture.remove() }
        let reader = PayloadReader(folder: fixture.payload, release: fixture.release)
        let fourGiB = sizesObject(standardSizeEntries().map {
            $0.0 == "runtime" ? ($0.0, "4294967296") : $0
        })

        try fixture.writeRawSizes(" \n" + fourGiB + "\n ")
        #expect(try await reader.unpackedSizes()?["runtime"] == 4_294_967_296)

        let sizes = fixture.payload.appending(path: "sizes.json")
        let padded = " \n" + fourGiB
        let limit = PayloadSizes.byteLimit
        try Data((padded + String(repeating: " ", count: limit - padded.utf8.count)).utf8).write(to: sizes)
        #expect(try await reader.unpackedSizes()?["runtime"] == 4_294_967_296)

        try Data((padded + String(repeating: " ", count: limit - padded.utf8.count + 1)).utf8).write(to: sizes)
        await expectOfflineIssue(.manifest) { _ = try await reader.unpackedSizes() }
    }

    @Test func readerRejectsNonRegularOrLinkedSizes() async throws {
        let fixture = try OfflineSpaceFixture(items: standardOfflineItems())
        defer { fixture.remove() }
        let reader = PayloadReader(folder: fixture.payload, release: fixture.release)
        let sizes = fixture.payload.appending(path: "sizes.json")
        try fixture.writeSizes(standardSizes())

        let real = fixture.root.appending(path: "real.json")
        try FileManager.default.moveItem(at: sizes, to: real)
        try FileManager.default.createSymbolicLink(at: sizes, withDestinationURL: real)
        await expectOfflineIssue(.manifest) { _ = try await reader.unpackedSizes() }

        try FileManager.default.removeItem(at: sizes)
        try FileManager.default.createDirectory(at: sizes, withIntermediateDirectories: false)
        await expectOfflineIssue(.manifest) { _ = try await reader.unpackedSizes() }

        try FileManager.default.removeItem(at: sizes)
        let realPayload = fixture.root.appending(path: "RealPayload")
        try FileManager.default.moveItem(at: fixture.payload, to: realPayload)
        try FileManager.default.createSymbolicLink(at: fixture.payload, withDestinationURL: realPayload)
        await expectOfflineIssue(.manifest) { _ = try await reader.unpackedSizes() }
    }

    @Test @MainActor func offlinePreflightReservesCompressedAndUncompressedBytes() async throws {
        let fixture = try OfflineSpaceFixture(items: standardOfflineItems())
        defer { fixture.remove() }
        try fixture.writeSizes(standardSizes())
        let setup = Setup(source: .payload(fixture.payload, release: fixture.release), root: fixture.install)
        setup.capacity = { _ in 16_000 }

        await setup.start()?.value

        #expect(setup.failure == .space(500))
        #expect(setup.total == 1500 && setup.bytesDone == 0)

        setup.capacity = { _ in 16_500 }
        setup.retry()
        await setup.start()?.value
        #expect(setup.failure == .storage)
    }

    @Test @MainActor func offlinePreflightWithoutSizesReservesCompressedBytesOnly() async throws {
        let fixture = try OfflineSpaceFixture(items: standardOfflineItems())
        defer { fixture.remove() }
        let setup = Setup(source: .payload(fixture.payload, release: fixture.release), root: fixture.install)
        setup.capacity = { _ in 1_500 }

        await setup.start()?.value

        #expect(setup.failure == .storage)
        #expect(setup.total == 1500 && setup.bytesDone == 0)
    }

    @Test @MainActor func unselectedOptionalPayloadIsExcludedFromSpacePreflight() async throws {
        var items = standardOfflineItems()
        items.append(.init(id: "models/extra", bytes: 700, required: false))
        let fixture = try OfflineSpaceFixture(items: items)
        defer { fixture.remove() }
        var sizes = standardSizes()
        sizes["models/extra"] = 700_000
        try fixture.writeSizes(sizes)
        let setup = Setup(source: .payload(fixture.payload, release: fixture.release), root: fixture.install)
        setup.chooseExtrasIndividually()
        setup.capacity = { _ in 16_500 }

        await setup.start()?.value

        #expect(setup.failure == .storage)
        #expect(setup.transfers.last?.phase == .waiting)
    }

    @Test @MainActor func offlinePreflightSaturatesWhenSizesOverflow() async throws {
        let items: [OfflineSpaceFixture.Item] = [
            .init(id: "runtime", bytes: Int64.max - 100),
            .init(id: "core", bytes: 1),
            .init(id: "models/selector", bytes: 1),
            .init(id: "models/prefilter", bytes: 1),
            .init(id: "models/stt", bytes: 1),
        ]
        let fixture = try OfflineSpaceFixture(items: items)
        defer { fixture.remove() }
        let sizes: [String: Int64] = [
            "runtime": 4_294_967_296,
            "core": 1,
            "models/selector": 1,
            "models/prefilter": 1,
            "models/stt": 1,
        ]
        try fixture.writeSizes(sizes)
        let setup = Setup(source: .payload(fixture.payload, release: fixture.release), root: fixture.install)
        setup.capacity = { _ in 0 }

        await setup.start()?.value

        #expect(setup.failure == .space(Int64.max))
    }
}
