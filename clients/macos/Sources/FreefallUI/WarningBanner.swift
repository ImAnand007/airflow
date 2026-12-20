import SwiftUI

/// A core notice shown in the menu until it is dismissed, with the pane that fixes it.
struct WarningBanner: View {
    let warning: String
    let strings: Strings
    let opensScreenRecording: Bool
    let openSettings: () -> Void
    let dismiss: () -> Void
    @Environment(\.colorScheme) private var scheme
    private var palette: Palette { Palette(scheme) }

    var body: some View {
        VStack(alignment: .leading, spacing: Design.Space.actions) {
            HStack(alignment: .firstTextBaseline, spacing: Design.Space.compact) {
                Image(systemName: "exclamationmark.triangle.fill").imageScale(.small)
                    .foregroundStyle(.orange).accessibilityHidden(true)
                Text(warning).figtree(Design.TypeSize.caption).foregroundStyle(palette.copy)
                    .fixedSize(horizontal: false, vertical: true)
                Spacer(minLength: 0)
            }
            HStack(spacing: Design.Space.actions) {
                if opensScreenRecording {
                    Button(strings.copy(.openScreenRecording), action: openSettings)
                        .buttonStyle(Press(height: Design.compactButton))
                }
                Button(strings.copy(.dismiss), action: dismiss)
                    .buttonStyle(Press(height: Design.compactButton))
            }
        }.padding(.horizontal, Design.Space.section).padding(.vertical, Design.Space.group).background(
            palette.shade.opacity(Design.Alpha.recessed), in: RoundedRectangle(cornerRadius: Design.cardRadius)
        )
    }
}

extension Strings {
    /// Whether a core notice is about the Screen Recording permission, so it can offer its pane.
    func warningNeedsScreenRecording(_ warning: String) -> Bool {
        warning.localizedCaseInsensitiveContains(text(.recording))
    }
}
