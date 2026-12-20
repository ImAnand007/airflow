import Foundation

/// Failures at the JSON lines boundary.
public enum ProtocolError: Error, Equatable {
    /// A record exceeded the byte budget.
    case oversized
    /// Malformed JSON or invalid fields.
    case invalid
    /// The version token was not integer one.
    case version
}

/// Collects complete records, leaving an unfinished tail behind at EOF.
public struct LineFramer: Sendable {
    static let limit = 1 << 20
    private var tail = Data()

    /// Starts at a record boundary.
    public init() {}

    /// Splits a pipe read on LF. Discard the connection on overflow.
    public mutating func append(_ bytes: Data) throws -> [Data] {
        var lines: [Data] = []
        for byte in bytes {
            if byte == 10 {
                lines.append(tail)
                tail = Data()
                continue
            }
            guard tail.count < Self.limit else { throw ProtocolError.oversized }
            tail.append(byte)
        }
        return lines
    }
}

/// A tagged record in one direction of the protocol.
public protocol Message: Sendable, Equatable, Codable {
    /// Wire discriminator.
    var type: String { get }
}

enum Field: String, CodingKey {
    case v, type, changes, settings, accounts, message, value, op, ms, background
    case isPrivate = "private"
}

private enum Unknown: Error { case type }

extension Message {
    /// Validates an unterminated UTF-8 line, ignoring future record types.
    public static func decode(line: Data) throws -> Self? {
        guard line.count <= LineFramer.limit else { throw ProtocolError.oversized }
        guard !line.contains(10), String(data: line, encoding: .utf8) != nil else { throw ProtocolError.invalid }
        do {
            // JSONDecoder coerces integral floating-point tokens to Int.
            let fields = try JSONSerialization.jsonObject(with: line) as? [String: Any]
            guard let version = fields?["v"] as? NSNumber, version == 1,
                  !["c", "d", "f"].contains(String(cString: version.objCType)) else { throw ProtocolError.version }
            return try JSONDecoder().decode(Self.self, from: line)
        } catch Unknown.type {
            return nil
        } catch let error as ProtocolError {
            throw error
        } catch {
            throw ProtocolError.invalid
        }
    }

    static func tag(_ decoder: Decoder) throws -> String {
        let fields = try decoder.container(keyedBy: Field.self)
        guard try fields.decode(Int.self, forKey: .v) == 1 else { throw ProtocolError.version }
        return try fields.decode(String.self, forKey: .type)
    }

    static func unknown() throws -> Never { throw Unknown.type }

    func header(_ encoder: Encoder) throws -> KeyedEncodingContainer<Field> {
        var fields = encoder.container(keyedBy: Field.self)
        try fields.encode(1, forKey: .v)
        try fields.encode(type, forKey: .type)
        return fields
    }
}

/// Serializes a record without its transport delimiter.
public func encode(_ message: some Message) throws -> Data {
    let line = try JSONEncoder().encode(message)
    guard line.count <= LineFramer.limit else { throw ProtocolError.oversized }
    return line
}
