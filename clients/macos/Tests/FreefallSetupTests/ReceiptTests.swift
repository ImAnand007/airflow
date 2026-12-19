@testable import FreefallSetup
import Darwin
import Foundation
import Testing

private struct ReceiptFixture {
    let root: URL
    var receipt: URL { root.appending(path: "installed.json") }

    init(isDirectoryCreated: Bool = true) throws {
        root = FileManager.default.temporaryDirectory.appending(path: UUID().uuidString)
        if isDirectoryCreated {
            try FileManager.default.createDirectory(at: root, withIntermediateDirectories: true)
        }
    }

    func remove() {
        try? FileManager.default.removeItem(at: root)
    }
}

@Test func receiptReturnsEmptyOnFirstRunAndCreatesRoot() throws {
    let fixture = try ReceiptFixture(isDirectoryCreated: false)
    defer { fixture.remove() }

    let recorded = try Receipt(root: fixture.root).load()

    #expect(recorded.isEmpty)
    var isDirectory: ObjCBool = false
    #expect(FileManager.default.fileExists(atPath: fixture.root.path, isDirectory: &isDirectory))
    #expect(isDirectory.boolValue)
}

@Test func receiptReadsValidRecordedDigests() throws {
    let fixture = try ReceiptFixture()
    defer { fixture.remove() }
    let expected = ["models/main": String(repeating: "a", count: 64)]
    try JSONEncoder().encode(expected).write(to: fixture.receipt)

    let recorded = try Receipt(root: fixture.root).load()

    #expect(recorded == expected)
}

@Test func receiptRejectsSymlinkedFile() throws {
    let fixture = try ReceiptFixture()
    defer { fixture.remove() }
    let target = fixture.root.appending(path: "real.json")
    try Data("{\"models/main\":\"digest\"}".utf8).write(to: target)
    try FileManager.default.createSymbolicLink(at: fixture.receipt, withDestinationURL: target)

    #expect(throws: SetupIssue.storage) {
        _ = try Receipt(root: fixture.root).load()
    }
}

@Test func receiptRejectsSymlinkedRoot() throws {
    let fixture = try ReceiptFixture()
    defer { fixture.remove() }
    let realRoot = fixture.root.appending(path: "Real")
    try FileManager.default.createDirectory(at: realRoot, withIntermediateDirectories: false)
    try Data("{}".utf8).write(to: realRoot.appending(path: "installed.json"))
    let link = fixture.root.appending(path: "Link")
    try FileManager.default.createSymbolicLink(at: link, withDestinationURL: realRoot)

    #expect(throws: SetupIssue.storage) {
        _ = try Receipt(root: link).load()
    }
}

@Test func receiptRejectsDirectoryInPlaceOfFile() throws {
    let fixture = try ReceiptFixture()
    defer { fixture.remove() }
    try FileManager.default.createDirectory(at: fixture.receipt, withIntermediateDirectories: false)

    #expect(throws: SetupIssue.storage) {
        _ = try Receipt(root: fixture.root).load()
    }
}

@Test func receiptRejectsFIFOWithoutBlocking() throws {
    let fixture = try ReceiptFixture()
    defer { fixture.remove() }
    try #require(mkfifo(fixture.receipt.path, 0o600) == 0)

    #expect(throws: SetupIssue.storage) {
        _ = try Receipt(root: fixture.root).load()
    }
}

@Test func receiptAllowsExactlyOneMegabyte() throws {
    let fixture = try ReceiptFixture()
    defer { fixture.remove() }
    let limit = 1024 * 1024
    let original = Data("{}".utf8)
    let padded = original + Data(repeating: 0x20, count: limit - original.count)
    try padded.write(to: fixture.receipt)

    let recorded = try Receipt(root: fixture.root).load()

    #expect(recorded.isEmpty)
}

@Test func receiptRejectsContentOverOneMegabyte() throws {
    let fixture = try ReceiptFixture()
    defer { fixture.remove() }
    let limit = 1024 * 1024
    let original = Data("{}".utf8)
    let oversized = original + Data(repeating: 0x20, count: limit - original.count + 1)
    try oversized.write(to: fixture.receipt)

    #expect(throws: SetupIssue.storage) {
        _ = try Receipt(root: fixture.root).load()
    }
}

@Test func receiptTreatsInvalidJSONAsEmptyAndLeavesFileUntampered() throws {
    let fixture = try ReceiptFixture()
    defer { fixture.remove() }
    let contents = Data("not-json".utf8)
    try contents.write(to: fixture.receipt)

    let recorded = try Receipt(root: fixture.root).load()

    #expect(recorded.isEmpty)
    #expect(try Data(contentsOf: fixture.receipt) == contents)
}

@Test func receiptTreatsEmptyFileAsEmptyAndLeavesFileUntampered() throws {
    let fixture = try ReceiptFixture()
    defer { fixture.remove() }
    let contents = Data()
    try contents.write(to: fixture.receipt)

    let recorded = try Receipt(root: fixture.root).load()

    #expect(recorded.isEmpty)
    #expect(try Data(contentsOf: fixture.receipt) == contents)
}

@Test func receiptTreatsTruncatedRecordAsEmptyAndLeavesFileUntampered() throws {
    let fixture = try ReceiptFixture()
    defer { fixture.remove() }
    let contents = Data("{\"models/main\":\"digest\"".utf8)
    try contents.write(to: fixture.receipt)

    let recorded = try Receipt(root: fixture.root).load()

    #expect(recorded.isEmpty)
    #expect(try Data(contentsOf: fixture.receipt) == contents)
}

@Test func receiptTreatsPartialRecordAsEmptyAndLeavesFileUntampered() throws {
    let fixture = try ReceiptFixture()
    defer { fixture.remove() }
    let digest = String(repeating: "a", count: 64)
    let contents = Data("{\"models/main\":\"\(digest)\",\"models/extra\":null}".utf8)
    try contents.write(to: fixture.receipt)

    let recorded = try Receipt(root: fixture.root).load()

    #expect(recorded.isEmpty)
    #expect(try Data(contentsOf: fixture.receipt) == contents)
}
