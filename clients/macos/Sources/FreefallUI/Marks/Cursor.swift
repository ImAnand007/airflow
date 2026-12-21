import CoreGraphics
import Foundation
import FreefallCore
import FreefallProtocol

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
            let line = rawLine.trimmingCharacters(in: .whitespaces)
            if line.isEmpty || line.hasPrefix("#") { continue }
            if !rawLine.hasPrefix(" ") && !rawLine.hasPrefix("\t") {
                if line == "pointer:" { isInPointer = true; continue }
                if isInPointer { break }
                continue
            }
            guard isInPointer, let colon = line.firstIndex(of: ":") else { continue }
            let key = line[..<colon].trimmingCharacters(in: .whitespaces)
            let rawValue = line[line.index(after: colon)...].split(separator: "#", maxSplits: 1).first
            let value = (rawValue ?? "").trimmingCharacters(in: .whitespaces)
            switch key {
            case "animate":
                if value == "true" { isAnimated = true }
                if value == "false" { isAnimated = false }
            case "ms":
                if let milliseconds = Double(value), milliseconds >= 0 { duration = milliseconds / 1000 }
            default: break
            }
        }

        return CursorMotionSettings(isAnimated: isAnimated, duration: duration)
    }
}

/// A movement of the virtual agent pointer returned when it changes place.
package struct CursorMotion: Equatable, Sendable {
    /// Where the pointer is now.
    package let from: CGPoint
    /// Where it is going.
    package let to: CGPoint
    /// How long the glide takes.
    package let duration: TimeInterval

    /// Carries one glide between two points.
    package init(from: CGPoint, to: CGPoint, duration: TimeInterval) {
        self.from = from
        self.to = to
        self.duration = duration
    }

    /// The glide from the pointer's current place to a new target, or nil to snap or stay.
    package static func retarget(current: CGPoint?, to target: CGPoint, reduceMotion: Bool,
                                 animate: Bool = true, duration: TimeInterval = 0.18) -> CursorMotion? {
        guard animate, duration > 0, let current, !reduceMotion, current != target else { return nil }

        return CursorMotion(from: current, to: target, duration: duration)
    }

    /// The glide under the configured pointer motion, or nil to snap or stay.
    package static func retarget(current: CGPoint?, to target: CGPoint, reduceMotion: Bool,
                                 settings: CursorMotionSettings) -> CursorMotion? {
        retarget(current: current, to: target, reduceMotion: reduceMotion,
                 animate: settings.isAnimated, duration: settings.duration)
    }
}

/// The newest live ring from this command on screen, which the virtual cursor follows.
package func agentCursorTarget(in layer: LayerModel, screens: [CGRect]) -> CGPoint? {
    guard layer.showsTargets, let startedAt = layer.commandStartedAt else { return nil }
    let rings = layer.marks.compactMap { mark -> Ring? in
        guard case .ring(let ring) = mark.content,
              mark.until - .milliseconds(Int64(ring.milliseconds)) >= startedAt else { return nil }
        return ring
    }
    guard let ring = rings.last, let target = placement(ring.frame, screens: screens) else { return nil }

    return CGPoint(x: target.midX, y: target.midY)
}
