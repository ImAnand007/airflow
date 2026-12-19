import Foundation

package struct Profile: Equatable {
    enum Field: String, CaseIterable {
        case name, email, username, phone

        var label: Copy {
            switch self {
            case .name: .name
            case .email: .email
            case .username: .username
            case .phone: .phone
            }
        }
    }

    private var lines: [String]
    package var yaml: String { lines.joined(separator: "\n") }

    package init(_ yaml: String) {
        lines = yaml.replacingOccurrences(of: "\r\n", with: "\n").components(separatedBy: "\n")
    }

    private func index(_ field: Field) -> Int? {
        lines.lastIndex { $0.hasPrefix(field.rawValue + ":") }
    }

    subscript(field: Field) -> String {
        get {
            guard let index = index(field) else { return "" }
            let scalar = lines[index].dropFirst(field.rawValue.count + 1).trimmingCharacters(in: .whitespaces)
            if scalar.hasPrefix("\""), let text = try? JSONDecoder().decode(String.self, from: Data(scalar.utf8)) {
                return text
            }
            if scalar.hasPrefix("'"), scalar.hasSuffix("'") {
                return scalar.dropFirst().dropLast().replacingOccurrences(of: "''", with: "'")
            }
            return scalar.components(separatedBy: " #")[0]
        }
        set {
            let quoted = newValue.replacingOccurrences(of: "'", with: "''")
                .components(separatedBy: .newlines).joined(separator: " ")
            let line = "\(field.rawValue): '\(quoted)'"
            if let index = index(field) { lines[index] = line }
            else { lines.insert(line, at: lines.last == "" ? lines.count - 1 : lines.count) }
        }
    }
}
