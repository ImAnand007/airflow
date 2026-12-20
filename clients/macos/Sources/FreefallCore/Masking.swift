import Foundation
import FreefallProtocol

private let secretPlaceholderPattern = #"\{secret\.\d+\}"#
package let maskedTranscriptGlyph = "•••"

extension Transcript {
    /// Words safe to show: secret placeholders from an older core become the masking glyph.
    package var displayText: String {
        guard containsSecretPlaceholder else { return text }

        return text.replacingOccurrences(
            of: secretPlaceholderPattern, with: maskedTranscriptGlyph, options: .regularExpression)
    }

    /// Whether the words can be sent again without resending hidden content.
    package var canRepeat: Bool {
        !text.isEmpty && !text.contains(maskedTranscriptGlyph) && !containsSecretPlaceholder
    }

    private var containsSecretPlaceholder: Bool {
        text.range(of: secretPlaceholderPattern, options: .regularExpression) != nil
    }
}
