import FreefallCore
import FreefallProtocol
import CoreGraphics

/// Global AppKit rectangle on a connected display, primary display first.
public func placement(_ frame: Frame, screens: [CGRect]) -> CGRect? {
    guard let primary = screens.first, frame.width > 0, frame.height > 0 else { return nil }
    let bounds = CGRect(x: primary.minX + frame.x, y: primary.maxY - frame.y - frame.height,
                        width: frame.width, height: frame.height)
    guard let screen = screens.first(where: { $0.contains(CGPoint(x: bounds.midX, y: bounds.midY)) }) else {
        return nil
    }
    return bounds.intersection(screen)
}

/// Time-dependent layer presentation.
public struct LayerModel: Sendable {
    /// Words during a command.
    public let transcript: String?
    /// Live answer and expiry.
    public let answer: Timed<Answer>?
    /// Live highlights and drawings.
    public let marks: [Timed<Overlay>]
    /// Unexpired notes in arrival order.
    public let notes: [Timed<Note>]
    /// Question while a decision is allowed.
    public let question: Confirmation?
    /// Microphone loudness while it is current.
    public let level: Double?
    /// Whether the reply shows steps instead of acting.
    public let isGuiding: Bool
    /// Whether the core is listening, thinking or acting.
    package let isWorking: Bool
    /// When the current command started working, for telling its rings from earlier ones.
    package let commandStartedAt: ContinuousClock.Instant?
    /// Whether the person chose to see the target cursor and ring.
    package let showsTargets: Bool
    /// Seconds until automatic refusal, rounded up.
    public let remaining: Int
    /// Earliest time at which to refresh this presentation.
    public let nextRefresh: ContinuousClock.Instant?

    /// Filters expired records without mutating session state.
    public init(_ status: CoreStatus, at now: ContinuousClock.Instant = .now) {
        switch status.state {
        case .listening, .thinking, .acting: transcript = status.transcript?.text
        default: transcript = nil
        }
        isGuiding = status.isGuiding || status.settings?.mode == .guide
            || (status.guidingUntil.map { $0 > now } ?? false)
        isWorking = status.working
        commandStartedAt = status.startedAt
        showsTargets = status.settings?.showTargets ?? true
        answer = status.answer.flatMap { $0.until > now ? $0 : nil }
        marks = status.marks.filter { $0.until > now }
        notes = status.notes.filter { $0.until > now }
        var deadlines = marks.map(\.until) + notes.map(\.until)
        let activity = [status.completedUntil, status.errorUntil, status.hintUntil, status.actionUntil]
        deadlines += activity.compactMap { $0 }.filter { $0 > now }
        if let answer { deadlines.append(answer.until) }
        if let until = status.levelUntil, until > now {
            level = status.level
            deadlines.append(until)
        } else {
            level = nil
        }
        if let deadline = status.deadline, deadline > now {
            question = status.pending
            let parts = (deadline - now).components
            remaining = Int(parts.seconds) + (parts.attoseconds > 0 ? 1 : 0)
            deadlines.append(deadline - .seconds(remaining - 1))
        } else {
            question = nil
            remaining = 0
        }
        nextRefresh = deadlines.min()
    }
}
