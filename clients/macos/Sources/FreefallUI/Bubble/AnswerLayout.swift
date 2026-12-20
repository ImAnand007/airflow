import Foundation

/// Where the answer bubble sits and how tall its text may grow.
package struct AnswerLayout {
    package static let inset: CGFloat = 36
    package let bottom: CGFloat
    let textHeight: CGFloat

    package init(visible: CGRect, bottom: CGFloat) {
        self.bottom = max(bottom, visible.minY)
        let available = visible.maxY - self.bottom - Self.inset - 2 * Design.Space.group
        textHeight = max(Design.chipHeight, available)
    }
}
