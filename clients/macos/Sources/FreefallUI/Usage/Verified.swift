/// Successes verified by a fast model, kept per category and model.
struct VerifiedRoute: Sendable, Hashable {
    let category: UsageLabel
    let model: String
    let succeeded: Int
    let attempts: Int
}
