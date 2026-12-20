struct UsageBudget: Sendable {
    let limit: Double
    let threshold: Double
    var spent = 0.0
    var pending = false
    var incomplete = false

    var fraction: Double { spent / limit }
    var warned: Bool { fraction >= threshold || incomplete }
    var remaining: Double { max(0, limit - spent) }
}
