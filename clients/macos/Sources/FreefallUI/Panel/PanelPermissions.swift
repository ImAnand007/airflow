import SwiftUI

/// The prompts the panel shows while the system has not allowed one of its permissions.
struct PanelPermissions: View {
    let guide: Guide
    @Environment(\.colorScheme) private var scheme
    private var strings: Strings { guide.strings }

    @ViewBuilder var body: some View {
        if !guide.missingPermissions.isEmpty {
            VStack(alignment: .leading, spacing: PanelDesign.buttonGap) {
                ForEach(guide.missingPermissions.indices, id: \.self) { index in
                    row(guide.missingPermissions[index])
                }
                Text(guide.permissionRelaunchHint).figtree(PanelDesign.labelSize)
                    .foregroundStyle(Palette(scheme).muted)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
    }

    @ViewBuilder private func row(_ permission: Permission) -> some View {
        switch permission.kind {
        case .inputMonitoring:
            InputMonitoringRow(granted: permission.granted, strings: strings) { guide.request(permission.kind) }
        case .microphone, .accessibility:
            PermissionRow(permission: permission, strings: strings) { guide.request(permission.kind) }
        }
    }
}
