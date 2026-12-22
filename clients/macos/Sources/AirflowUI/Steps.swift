/// One drawing of a guide reply, numbered in the order it arrived.
public struct GuideStep: Equatable, Sendable {
    /// Position in the reply, starting at one.
    public let number: Int
    /// The drawing's own words, without the number.
    public let label: String
    /// Whether this is the step the reply is showing now.
    public let isCurrent: Bool

    /// Names the step and where it sits in the reply.
    public init(number: Int, label: String, isCurrent: Bool) {
        self.number = number
        self.label = label
        self.isCurrent = isCurrent
    }

    /// The words drawn beside the shape: the number, then the label when it has one.
    public var drawnLabel: String {
        label.isEmpty ? "\(number)" : "\(number). \(label)"
    }
}

/// Numbers the drawings of one guide reply in arrival order, the latest being the current step.
public func guideSteps(_ labels: [String]) -> [GuideStep] {
    labels.enumerated().map { index, label in
        GuideStep(number: index + 1, label: label, isCurrent: index == labels.count - 1)
    }
}
