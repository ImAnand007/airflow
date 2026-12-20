import SwiftUI

/// The permission row the onboarding stage and the menu panel share.
struct PermissionRow: View {
    let permission: Permission
    let strings: Strings
    let action: () -> Void
    @Environment(\.colorScheme) private var scheme
    private var palette: Palette { Palette(scheme) }

    var body: some View {
        let shape = RoundedRectangle(cornerRadius: Design.keyRadius)
        return HStack(spacing: Design.Space.section) {
            glyph.foregroundStyle(palette.muted)
            VStack(alignment: .leading, spacing: Design.Space.caption) {
                Text(strings.text(name)).figtree(Design.TypeSize.permission, .semibold)
                Text(strings.copy(purpose)).figtree(Design.TypeSize.detail).foregroundStyle(palette.muted)
                if permission.needsSettings {
                    Text(strings.copy(.microphoneSettingsHint)).figtree(Design.TypeSize.caption).foregroundStyle(
                        palette.muted)
                }
            }.frame(maxWidth: .infinity, alignment: .leading)
            if permission.granted {
                Text(strings.text(.granted)).figtree(Design.TypeSize.detail, .semibold).foregroundStyle(palette.success)
            } else {
                Button(permission.needsSettings ? strings.copy(.openSettings) : strings.text(.allow), action: action)
                    .buttonStyle(Press()).fixedSize()
            }
        }.padding(.horizontal, Design.Space.inset).padding(.vertical, Design.Space.control).background(
            palette.paper.opacity(Design.Alpha.field), in: shape
        )
        .overlay(shape.strokeBorder(palette.shade.opacity(Design.Alpha.hairline)))
    }

    private var glyph: Glyph { permission.kind == .microphone ? Glyph.microphone : Glyph.pointer }
    private var name: Strings.Label { permission.kind == .microphone ? .microphone : .accessibility }
    private var purpose: Copy { permission.kind == .microphone ? .microphone : .access }
}

/// The Input Monitoring row the menu panel shows when the permission is missing.
struct InputMonitoringRow: View {
    let granted: Bool
    let strings: Strings
    let action: () -> Void
    @Environment(\.colorScheme) private var scheme
    private var palette: Palette { Palette(scheme) }

    var body: some View {
        let shape = RoundedRectangle(cornerRadius: Design.keyRadius)
        let labels = Permission(kind: .inputMonitoring, granted: granted, needsSettings: false).accessibility(
            in: strings)
        return HStack(spacing: Design.Space.section) {
            Image(systemName: "keyboard").font(.system(size: Design.iconSize)).foregroundStyle(palette.muted)
                .frame(width: Design.iconSize, height: Design.iconSize).accessibilityHidden(true)
            VStack(alignment: .leading, spacing: Design.Space.caption) {
                Text(strings.text(.inputMonitoring)).figtree(Design.TypeSize.permission, .semibold)
                Text(strings.text(.inputMonitoringPurpose)).figtree(Design.TypeSize.detail).foregroundStyle(
                    palette.muted)
            }.frame(maxWidth: .infinity, alignment: .leading)
            if granted {
                Text(strings.text(.granted)).figtree(Design.TypeSize.detail, .semibold).foregroundStyle(palette.success)
                    .accessibilityLabel(labels.label).accessibilityValue(labels.value)
                    .accessibilityIdentifier(labels.identifier)
            } else {
                Button(strings.text(.allow), action: action).buttonStyle(Press()).fixedSize()
                    .accessibilityLabel(labels.label).accessibilityValue(labels.value)
                    .accessibilityIdentifier(labels.identifier)
            }
        }.padding(.horizontal, Design.Space.inset).padding(.vertical, Design.Space.control).background(
            palette.paper.opacity(Design.Alpha.field), in: shape
        )
        .overlay(shape.strokeBorder(palette.shade.opacity(Design.Alpha.hairline)))
    }
}
