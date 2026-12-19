/// Global points measured from the primary display's upper left.
public struct Frame: Codable, Equatable, Sendable {
    /// Origin and extent.
    public let x, y, width, height: Double

    /// Requires exactly four numbers.
    public init(from decoder: Decoder) throws {
        var numbers = try decoder.unkeyedContainer()
        x = try numbers.decode(Double.self)
        y = try numbers.decode(Double.self)
        width = try numbers.decode(Double.self)
        height = try numbers.decode(Double.self)
        guard numbers.isAtEnd else { throw ProtocolError.invalid }
    }

    /// Writes the compact tuple.
    public func encode(to encoder: Encoder) throws {
        try [x, y, width, height].encode(to: encoder)
    }
}

/// Timed target highlight.
public struct Ring: Codable, Equatable, Sendable {
    /// Target bounds.
    public let frame: Frame
    /// Caption.
    public let label: String
    /// Lifetime in milliseconds.
    public let milliseconds: UInt32
    enum CodingKeys: String, CodingKey { case frame, label, milliseconds = "ms" }
}

/// Mark styles understood by this client.
public enum MarkShape: String, Codable, Sendable {
    /// Target outlines, emphasis, pointer or standalone label.
    case circle, box, underline, highlight, arrow, text

    /// Keeps future shapes visible as a box.
    public init(from decoder: Decoder) throws {
        let name = try decoder.singleValueContainer().decode(String.self)
        self = Self(rawValue: name) ?? .box
    }
}

/// Screen annotation.
public struct Drawing: Codable, Equatable, Sendable {
    /// Target bounds.
    public let frame: Frame
    /// Optional caption, empty when unused.
    public let label: String
    /// How to mark the target.
    public let shape: MarkShape
    /// Lifetime override in milliseconds.
    public let milliseconds: UInt32?
    enum CodingKeys: String, CodingKey { case frame, label, shape, milliseconds = "ms" }
}

/// Short message beside an element or above the transcript.
public struct Note: Codable, Equatable, Sendable {
    /// Bubble content.
    public let text: String
    /// Target bounds when anchored.
    public let frame: Frame?
    /// Lifetime override in milliseconds.
    public let milliseconds: UInt32?
    enum CodingKeys: String, CodingKey { case frame, text, milliseconds = "ms" }
}

/// Commands for the transparent layer.
public enum Overlay: Codable, Equatable, Sendable {
    /// Highlight a target.
    case ring(Ring)
    /// Add an annotation.
    case draw(Drawing)
    /// Show a message.
    case note(Note)
    /// Remove all marks.
    case clear

    /// Validates the fields required by the operation.
    public init(from decoder: Decoder) throws {
        let fields = try decoder.container(keyedBy: Field.self)
        let operation = try fields.decode(String.self, forKey: .op)
        if operation == "draw" || operation == "note", fields.contains(.ms), try fields.decodeNil(forKey: .ms) {
            throw ProtocolError.invalid
        }
        switch operation {
        case "ring": self = .ring(try Ring(from: decoder))
        case "draw": self = .draw(try Drawing(from: decoder))
        case "note": self = .note(try Note(from: decoder))
        case "clear": self = .clear
        default: throw ProtocolError.invalid
        }
    }

    /// Writes the operation alongside its fields.
    public func encode(to encoder: Encoder) throws {
        var fields = encoder.container(keyedBy: Field.self)
        switch self {
        case .ring(let ring):
            try fields.encode("ring", forKey: .op)
            try ring.encode(to: encoder)
        case .draw(let drawing):
            try fields.encode("draw", forKey: .op)
            try drawing.encode(to: encoder)
        case .note(let note):
            try fields.encode("note", forKey: .op)
            try note.encode(to: encoder)
        case .clear: try fields.encode("clear", forKey: .op)
        }
    }
}
