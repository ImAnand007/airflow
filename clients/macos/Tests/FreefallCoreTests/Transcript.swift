import Foundation
import FreefallCore
import FreefallProtocol
import Testing

private func transcript(_ text: String) throws -> Transcript {
    let record = try JSONSerialization.data(withJSONObject: [
        "v": 1, "type": "transcript", "text": text, "lang": "en", "final": true,
    ])
    guard case .transcript(let transcript) = try #require(try CoreMessage.decode(line: record)) else {
        throw ProtocolError.invalid
    }
    return transcript
}

@Test func secretPlaceholdersAreReplacedWithTheMaskingGlyphForDisplay() throws {
    let words = try transcript("hidden {secret.1} and {secret.12}")

    #expect(words.displayText == "hidden ••• and •••")
}

@Test func aTranscriptWithPlaceholdersOrTheMaskingGlyphCannotBeRepeated() throws {
    let placeholder = try transcript("hidden {secret.1}")
    let masked = try transcript("hidden •••")

    #expect(!placeholder.canRepeat)
    #expect(!masked.canRepeat)
}

@Test func aPlainTranscriptDisplaysUnchangedAndCanBeRepeated() throws {
    let words = try transcript("open Notes")

    #expect(words.displayText == "open Notes")
    #expect(words.canRepeat)
}

@Test func anEmptyTranscriptCannotBeRepeated() throws {
    #expect(!(try transcript("")).canRepeat)
}
