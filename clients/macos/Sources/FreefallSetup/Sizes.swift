import Foundation

enum PayloadSizes {
    static let byteLimit = 1024 * 1024
    private static let maximumUncompressedBytes: Int64 = 4 * 1024 * 1024 * 1024
    private static let separators: Set<UInt8> = [0x20, 0x09, 0x0A, 0x0D, 0x7B, 0x7D, 0x3A, 0x2C]

    /// Map every manifest destination to its validated uncompressed archive size.
    static func decode(_ data: Data, for manifest: Manifest) throws -> [String: Int64] {
        try validateLexicalTokens(data)

        guard let entries = try? JSONDecoder().decode([String: Int64].self, from: data),
              entries.count == manifest.items.count else { throw SetupIssue.manifest }

        var sizes: [String: Int64] = [:]
        for item in manifest.items {
            guard let size = entries[item.unpackTo],
                  size > 0, size <= maximumUncompressedBytes else { throw SetupIssue.manifest }
            sizes[item.unpackTo] = size
        }

        return sizes
    }

    private static func validateLexicalTokens(_ data: Data) throws {
        var keys = Set<String>()
        var index = 0
        let bytes = [UInt8](data)

        while index < bytes.count {
            let byte = bytes[index]
            if byte == 0x22 {
                let key = try scanKey(bytes, at: &index)
                guard keys.insert(key).inserted else { throw SetupIssue.manifest }
            } else if byte >= 0x30 && byte <= 0x39 {
                try scanNumber(bytes, at: &index)
            } else if !Self.separators.contains(byte) {
                throw SetupIssue.manifest
            } else {
                index += 1
            }
        }
    }

    private static func scanKey(_ bytes: [UInt8], at index: inout Int) throws -> String {
        let start = index + 1
        index = start
        while index < bytes.count, bytes[index] != 0x22 {
            let byte = bytes[index]
            guard byte >= 0x20, byte <= 0x7E, byte != 0x5C else { throw SetupIssue.manifest }
            index += 1
        }
        guard index < bytes.count else { throw SetupIssue.manifest }
        let key = String(decoding: bytes[start..<index], as: UTF8.self)
        index += 1
        return key
    }

    private static func scanNumber(_ bytes: [UInt8], at index: inout Int) throws {
        let start = index
        while index < bytes.count, bytes[index] >= 0x30, bytes[index] <= 0x39 { index += 1 }
        guard index - start == 1 || bytes[start] != 0x30 else { throw SetupIssue.manifest }
    }
}
