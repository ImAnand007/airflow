import Foundation

enum UsagePeriod: String, CaseIterable, Sendable {
    case today, week, month, all

    func start(ending now: Date, calendar: Calendar) -> Date {
        let offset: Int
        switch self {
        case .today: offset = 0
        case .week: offset = -6
        case .month: offset = -29
        case .all: return Date(timeIntervalSince1970: 0)
        }
        let today = calendar.startOfDay(for: now)
        return calendar.date(byAdding: .day, value: offset, to: today) ?? today
    }
}

enum UsageRoute: String, CaseIterable, Sendable {
    case rules, local, cloud
}

struct UsageSource: Hashable, Sendable {
    enum Kind: String, Sendable { case command, model, speech }
    let kind: Kind
    let provider: String
    let model: String

    var subscription: Bool { provider == "chatgpt" || provider == "claude" }
    var billed: Bool { kind == .model && provider != "local" && !subscription }
}

struct UsageEvent: Sendable {
    enum Outcome: String, Sendable { case ok, error, cancelled, interrupted, auth, quota }
    let date: Date
    let source: UsageSource
    let outcome: Outcome
    var duration: Double?
    var first: Double?
    var input: Int?
    var output: Int?
    var cached: Int?
    var reasoning: Int?
    var cost: Double?
    var images = 0
    var actions = 0
    var seconds: Double?
}

struct UsageMeasure<Number: AdditiveArithmetic & Sendable>: Sendable {
    private(set) var count = 0
    private(set) var sum: Number?

    mutating func include(_ measurement: Number?) {
        guard let measurement else { return }
        count += 1
        sum = (sum ?? .zero) + measurement
    }
}

struct UsageTotals: Sendable {
    private(set) var count = 0
    private(set) var errors = 0
    private(set) var cancelled = 0
    private(set) var images = 0
    private(set) var actions = 0
    private(set) var seconds = UsageMeasure<Double>()
    private(set) var cost = UsageMeasure<Double>()
    private(set) var input = UsageMeasure<Int>()
    private(set) var output = UsageMeasure<Int>()
    private(set) var cached = UsageMeasure<Int>()
    private(set) var reasoning = UsageMeasure<Int>()
    private(set) var first = UsageLatency()
    private(set) var duration = UsageLatency()

    mutating func include(_ event: UsageEvent) {
        count += 1
        switch event.outcome {
        case .error, .auth, .quota: errors += 1
        case .cancelled, .interrupted: cancelled += 1
        case .ok: break
        }
        images += event.images
        actions += event.actions
        seconds.include(event.seconds)
        cost.include(event.cost)
        input.include(event.input)
        output.include(event.output)
        cached.include(event.cached)
        reasoning.include(event.reasoning)
        first.include(event.first)
        duration.include(event.duration)
    }
}

struct UsageLatency: Sendable {
    private var samples = [Double]()
    private(set) var median: Double?
    private(set) var p95: Double?

    mutating func include(_ milliseconds: Double?) {
        if let milliseconds { samples.append(milliseconds) }
    }

    mutating func finish() {
        guard !samples.isEmpty else { return }
        samples.sort()
        let middle = samples.count / 2
        median = (samples[(samples.count - 1) / 2] + samples[middle]) / 2
        p95 = samples[Int(ceil(0.95 * Double(samples.count))) - 1]
        samples.removeAll(keepingCapacity: false)
    }
}

struct UsageSummary: Sendable {
    var verified: [VerifiedRoute] = []
    var enabled = true
    var daily = [Date: [UsageRoute: Int]]()
    var groups = [UsageSource: UsageTotals]()
    var commands = UsageTotals()
    var charges = UsageMeasure<Double>()
    var requests = 0
    var audio = UsageMeasure<Double>()
    var pictures = 0

    var models: [UsageSource] {
        groups.keys.filter { $0.kind != .command }.sorted { ($0.provider, $0.model) < ($1.provider, $1.model) }
    }

    var localFraction: Double? {
        guard commands.count > 0 else { return nil }
        return Double(commands.count - count(.cloud)) / Double(commands.count)
    }

    func count(_ route: UsageRoute) -> Int {
        groups[UsageSource(kind: .command, provider: route.rawValue, model: "")]?.count ?? 0
    }

    mutating func include(_ event: UsageEvent, calendar: Calendar) {
        groups[event.source, default: UsageTotals()].include(event)
        if event.source.billed {
            requests += 1
            charges.include(event.cost)
        }
        if event.source.kind == .speech { audio.include(event.seconds) }
        if event.source.kind == .model { pictures += event.images }
        guard event.source.kind == .command, let route = UsageRoute(rawValue: event.source.provider) else { return }
        commands.include(event)
        let day = calendar.startOfDay(for: event.date)
        daily[day, default: [:]][route, default: 0] += 1
    }

    mutating func finish() {
        commands.finish()
        for key in groups.keys {
            groups[key]?.finish()
        }
    }
}

extension UsageTotals {
    mutating func finish() {
        first.finish()
        duration.finish()
    }
}
