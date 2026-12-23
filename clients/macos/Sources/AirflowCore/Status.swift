import Foundation
import AirflowProtocol

private let markLimit = 24
private let noteLimit = 4

/// How a command ended without being done.
package enum Shortfall: Equatable, Sendable {
    /// It failed or was halted.
    case failed
    /// It needed a model and no account is connected.
    case needsModel
}

/// Latest known state of one child process.
public struct CoreStatus: Sendable, Equatable {
    /// Capabilities from the initial handshake.
    public private(set) var capabilities: Ready?
    /// Whether the child accepts commands.
    public private(set) var isReady = false
    /// Activity, initially waiting for startup.
    public private(set) var state: CoreState = .loading
    /// Whether a judge request for the current task is in flight.
    package private(set) var isChecking = false
    /// Whether the current command runs under guide behaviour, whatever the saved mode.
    package private(set) var isGuiding = false
    /// When the drawings of the reply that guided stop being on screen.
    package private(set) var guidingUntil: ContinuousClock.Instant?
    /// The app a command works in while another app is in front.
    public private(set) var backgroundApp: String?
    /// Last microphone loudness and when it stops being current.
    public private(set) var level: Double?
    public private(set) var levelUntil: ContinuousClock.Instant?
    /// Last acknowledged preferences.
    public private(set) var settings: Settings?
    /// Model ids the core reported for each vendor.
    public private(set) var modelsByVendor: [String: [String]] = [:]
    /// Arrival count of model listings per vendor.
    private var modelListingRevisions: [String: UInt64] = [:]
    /// Last heard words.
    public private(set) var transcript: Transcript?
    /// Last execution result.
    public private(set) var action: Action?
    package private(set) var steps: [Action] = []
    package private(set) var completedUntil: ContinuousClock.Instant?
    package private(set) var errorUntil: ContinuousClock.Instant?
    package private(set) var hintUntil: ContinuousClock.Instant?
    package private(set) var actionUntil: ContinuousClock.Instant?
    package private(set) var startedAt: ContinuousClock.Instant?
    package private(set) var elapsed: Duration?
    /// The cloud model and the cost of the last command, nil when the core reported none.
    package private(set) var spent: Spent?
    /// Why the last command was not done, nil while it runs and after one that was.
    package private(set) var shortfall: Shortfall?
    package var working: Bool { [.acting, .listening, .thinking].contains(state) }
    /// Last response with display deadline.
    public private(set) var answer: Timed<Answer>?
    package private(set) var answerID: UInt64 = 0
    /// Current annotations.
    public private(set) var marks: [Timed<Overlay>] = []
    /// Messages retained independently of target marks.
    public private(set) var notes: [Timed<Note>] = []
    /// Outstanding decision.
    public private(set) var pending: Confirmation?
    /// Automatic refusal deadline.
    public private(set) var deadline: ContinuousClock.Instant?
    /// Last privacy check.
    public private(set) var permissions: Permissions?
    /// Active transfers by name.
    public private(set) var downloads: [String: Download] = [:]
    /// Most recent notice.
    public private(set) var warning: String?
    /// Most recent server failure.
    public private(set) var error: Failure?
    /// Local connection failure.
    public private(set) var issue: SessionIssue?
    /// Progress of the latest history clear request.
    public private(set) var historyClear: HistoryClearState = .idle
    /// How much history the latest successful clear forgot.
    public var historyCleared: HistorySummary? {
        guard case .cleared(let summary) = historyClear else { return nil }
        return summary
    }
    /// What the core last said it learned.
    public private(set) var learned: Learned?
    /// Progress of the latest file of learned skills.
    public private(set) var learnedSharing: LearnedSharing = .idle
    /// The last picture of the screen the cloud planner was given during the current command.
    public private(set) var looked: Looked?

    private static let errorDuration = Duration.seconds(6)
    /// An error with a button stays long enough to reach it.
    private static let actionableErrorDuration = Duration.seconds(20)

    /// Begins before hello.
    public init() {}

    /// How many model listings the core has reported for a vendor.
    package func modelListingRevision(for vendor: String) -> UInt64 {
        modelListingRevisions[vendor] ?? 0
    }

    /// Applies one fully validated event at its arrival time.
    public mutating func apply(_ event: CoreMessage, at now: ContinuousClock.Instant = .now) {
        switch event {
        case .ready(let ready):
            capabilities = ready
            settings = ready.settings
            isReady = true
            state = .stopped
            dismiss()
        case .accounts(let accounts): capabilities?.accounts = accounts
        case .state(let activity):
            isChecking = activity.checking ?? false
            isGuiding = activity.guiding ?? false
            backgroundApp = activity.background?.app
            transition(activity.value, at: now)
            spent = activity.spent ?? spent
            if activity.failed == true { shortfall = shortfall ?? (error?.needsModel == true ? .needsModel : .failed) }
        case .settings(let preferences): settings = preferences
        case .models(let list):
            modelsByVendor[list.vendor] = list.ids
            modelListingRevisions[list.vendor, default: 0] += 1
        case .transcript(let words): transcript = words
        case .action(let step):
            action = step
            actionUntil = now + .seconds(2)
            if steps.count == 24 { steps.removeFirst() }
            steps.append(step)
        case .answer(let response):
            answerID += 1
            answer = Timed(content: response, until: now + Self.answerDuration(response.text))
        case .overlay(let overlay): annotate(overlay, at: now)
        case .level(let loudness):
            level = loudness.value
            levelUntil = now + .milliseconds(400)
        case .historyCleared(let summary):
            historyClear = .cleared(summary)
            clearLastRequest()
        case .learned(let summary):
            learned = summary
            learnedSharing.finish(skills: summary.shared)
        case .looked(let picture): looked = picture
        case .confirmRequest(let question):
            pending = question
            deadline = now + .seconds(question.timeoutSeconds)
        case .confirmClosed(let closure):
            if pending?.id == closure.id { dismiss() }
        case .permissions(let access): permissions = access
        case .download(let transfer): downloads[transfer.name] = transfer.done == transfer.total ? nil : transfer
        case .warning(let message): warning = message
        case .error(let failure):
            error = failure
            errorUntil = now + (failure.needsModel ? Self.actionableErrorDuration : Self.errorDuration)
            if failure.fatal {
                finish(nil)
            } else if historyClear == .clearing {
                historyClear = .failed
            } else {
                learnedSharing.fail()
            }
        case .bye: finish(nil)
        }
    }

    private mutating func clearLastRequest() {
        transcript = nil
        action = nil
        actionUntil = nil
        steps.removeAll()
        answer = nil
        completedUntil = nil
        elapsed = nil
        spent = nil
        shortfall = nil
        looked = nil
        error = nil
        errorUntil = nil
    }

    private mutating func transition(_ activity: CoreState, at now: ContinuousClock.Instant) {
        if activity == .stopped {
            dismiss()
        }

        let wasWorking = working
        if state == .stopped && (activity == .loading || activity == .idle) && error?.fatal != true {
            error = nil
            errorUntil = nil
        }
        let shouldHint = activity == .idle && (state == .loading || state == .stopped) && settings?.activation == .hold
        hintUntil = shouldHint ? now + .seconds(2) : nil
        state = activity
        if working && !wasWorking {
            startedAt = now
            completedUntil = nil
            elapsed = nil
            spent = nil
            shortfall = nil
            transcript = nil
            answer = nil
            error = nil
            errorUntil = nil
            steps.removeAll()
            action = nil
            actionUntil = nil
            looked = nil
        } else if wasWorking && !working {
            completedUntil = now + .seconds(2)
            looked = nil
            elapsed = startedAt.map { now - $0 }
        }
    }

    mutating func dismiss() {
        pending = nil
        deadline = nil
    }

    package mutating func beginHistoryClear() {
        historyClear = .clearing
    }

    package mutating func resetHistoryClear() {
        historyClear = .idle
    }

    package mutating func beginLearnedSharing(_ direction: LearnedSharing.Direction) {
        learnedSharing = .running(direction)
    }

    /// Clears the visible answer once the person dismisses it.
    package mutating func dismissAnswer(id: UInt64) -> Bool {
        guard id == answerID, answer != nil else { return false }

        answer = nil
        return true
    }

    /// Clears the visible notice once the person dismisses it.
    package mutating func dismissWarning() -> Bool {
        guard warning != nil else { return false }

        warning = nil
        return true
    }

    /// Allow about fourteen characters a second, with a six-second minimum.
    static func answerDuration(_ text: String) -> Duration {
        .seconds(max(6, text.count / 14 + 3))
    }

    mutating func finish(_ reason: SessionIssue?) {
        dismiss()
        state = .stopped
        isReady = false
        isChecking = false
        isGuiding = false
        issue = reason
        marks.removeAll()
        notes.removeAll()
        guidingUntil = nil
        downloads.removeAll()
        answer = nil
        historyClear = .idle
        learnedSharing = .idle
    }

    private mutating func annotate(_ overlay: Overlay, at now: ContinuousClock.Instant) {
        marks.removeAll { $0.until <= now }
        notes.removeAll { $0.until <= now }
        let lifetime: Duration
        switch overlay {
        case .ring(let ring): lifetime = .milliseconds(ring.milliseconds)
        case .draw(let drawing):
            lifetime = .milliseconds(drawing.milliseconds ?? 6000)
            if isGuiding { guidingUntil = max(guidingUntil ?? now, now + lifetime) }
        case .note(let note):
            lifetime = .milliseconds(note.milliseconds ?? 5000)
            guard lifetime > .zero else { return }
            if notes.count == noteLimit { notes.removeFirst() }
            notes.append(Timed(content: note, until: now + lifetime))
            return
        case .clear:
            marks.removeAll()
            notes.removeAll()
            guidingUntil = nil
            return
        }
        guard lifetime > .zero else { return }
        if marks.count == markLimit { marks.removeFirst() }
        marks.append(Timed(content: overlay, until: now + lifetime))
    }
}
