import FreefallProtocol
import SwiftUI

/// The mode switch the menu shows and changes in one click.
struct MenuModeRow: View {
    let guide: Guide
    private var strings: Strings { guide.strings }

    var body: some View {
        HStack(spacing: Design.Space.compact) {
            Text(strings.copy(.mode))
            Spacer(minLength: 0)
            Picker("", selection: Binding(get: { guide.mode }, set: { guide.setMode($0) })) {
                Text(strings.copy(.modeAct)).tag(Mode.act)
                Text(strings.copy(.modeGuide)).tag(Mode.guide)
            }.pickerStyle(.segmented).labelsHidden().frame(width: Design.compactButton * 2)
        }.figtree(Design.TypeSize.row).frame(minHeight: Design.menuRowHeight)
    }
}

/// The live spoken conversation, with its clear stop control.
struct MenuConversationRow: View {
    let guide: Guide
    private var strings: Strings { guide.strings }

    var body: some View {
        HStack(spacing: Design.Space.compact) {
            Image(systemName: "waveform").foregroundStyle(Design.accent).accessibilityHidden(true)
            Text(strings.copy(.liveConversation))
            Spacer(minLength: 0)
            Button(strings.copy(.stopConversation), action: guide.stopConversation)
                .buttonStyle(Press(height: Design.compactButton))
        }.figtree(Design.TypeSize.row).frame(minHeight: Design.menuRowHeight)
    }
}

/// A recoverable notice from the core, shown until the person dismisses it.
struct MenuWarning: View {
    let guide: Guide
    private var strings: Strings { guide.strings }

    var body: some View {
        if let warning = guide.warning {
            WarningBanner(
                warning: warning, strings: strings,
                opensScreenRecording: strings.warningNeedsScreenRecording(warning),
                openSettings: guide.openScreenRecordingSettings,
                dismiss: guide.dismissWarning)
        }
    }
}
