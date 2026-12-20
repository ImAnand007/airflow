import Foundation

/// What the person answered in the direct-action example.
package enum MailAnswer: Sendable {
    case trySend
    case skip
}

package struct Practice {
    package var step = 0
    package var completed: Set<Int> = [5]
    package var started: Set<Int> = []
    package var mailAnswer: MailAnswer?
    private var pressed: ContinuousClock.Instant?
    private var escape: ContinuousClock.Instant?
    var holding: Bool { pressed != nil }
    package init() {}

    package mutating func hold(_ down: Bool, at now: ContinuousClock.Instant = .now) {
        guard step == 1 || step == 2 else { return }
        started.insert(step)
        if down {
            pressed = pressed ?? now
            return
        }
        if let pressed, now - pressed > .milliseconds(350) { completed.insert(step) }
        pressed = nil
    }

    package mutating func cancelHold() { pressed = nil }

    package mutating func stop(at now: ContinuousClock.Instant = .now) {
        guard step == 4 else { return }
        started.insert(step)
        if let escape, now - escape < .milliseconds(600) { completed.insert(step) }
        escape = now
    }

    package mutating func answerMail(_ answer: MailAnswer) {
        mailAnswer = answer
        completed.insert(3)
    }

    /// Whether a clip still stands in for the live stage on this step.
    package func showsClip(for step: Int, reduceMotion: Bool, hasClip: Bool) -> Bool {
        guard hasClip, !reduceMotion, OnboardingClip.forStep(step) != nil else { return false }
        return !completed.contains(step) && !started.contains(step)
    }

    package mutating func move(_ offset: Int) {
        pressed = nil
        escape = nil
        started.removeAll()
        step = min(5, max(0, step + offset))
    }
}
