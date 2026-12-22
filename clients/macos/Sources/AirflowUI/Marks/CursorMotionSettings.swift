import Foundation

/// How the agent pointer moves: whether it glides, and how long a glide takes.
package struct CursorMotionSettings: Equatable, Sendable {
    /// Whether the pointer glides instead of snapping.
    package let isAnimated: Bool
    /// How long a glide takes in seconds.
    package let duration: TimeInterval

    /// The shipped pointer motion.
    package static let standard = CursorMotionSettings(isAnimated: true, duration: 0.18)

    /// Carries one pointer motion configuration.
    package init(isAnimated: Bool, duration: TimeInterval) {
        self.isAnimated = isAnimated
        self.duration = duration
    }

    /// Reads `pointer.animate` and `pointer.ms` from the core's data/fast.yaml.
    package static func read(fromCoreDirectory directory: URL) -> CursorMotionSettings {
        let file = directory.appending(path: "data/fast.yaml")
        guard let text = try? String(contentsOf: file, encoding: .utf8) else { return .standard }

        return parse(text)
    }

    /// Reads the pointer block of a fast configuration, keeping the standard motion when absent.
    package static func parse(_ yaml: String) -> CursorMotionSettings {
        var isAnimated = standard.isAnimated
        var duration = standard.duration
        var isInPointer = false
        for rawLine in yaml.components(separatedBy: .newlines) {
            let line = rawLine.prefix { $0 != "#" }.trimmingCharacters(in: .whitespaces)
            if line.isEmpty || line.hasPrefix("#") { continue }
            if !rawLine.hasPrefix(" ") && !rawLine.hasPrefix("\t") {
                if line == "pointer:" { isInPointer = true; continue }
                if isInPointer { break }
                continue
            }
            guard isInPointer, let colon = line.firstIndex(of: ":") else { continue }
            let key = line[..<colon].trimmingCharacters(in: .whitespaces)
            let value = line[line.index(after: colon)...].trimmingCharacters(in: .whitespaces).lowercased()
            switch key {
            case "animate":
                if value == "true" { isAnimated = true }
                if value == "false" { isAnimated = false }
            case "ms":
                if let milliseconds = Double(value), milliseconds.isFinite, milliseconds >= 0 { duration = milliseconds / 1000 }
            default: break
            }
        }

        return CursorMotionSettings(isAnimated: isAnimated, duration: duration)
    }
}
