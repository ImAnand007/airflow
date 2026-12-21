import CoreGraphics
import Foundation
import FreefallCore
import FreefallProtocol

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
