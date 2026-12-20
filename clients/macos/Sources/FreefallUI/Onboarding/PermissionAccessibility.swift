struct PermissionAccessibility: Equatable {
    let identifier: String
    let label: String
    let value: String
}

extension Permission {
    func accessibility(in strings: Strings) -> PermissionAccessibility {
        let state = strings.text(granted ? .granted : .needed)
        let key = permissionIdentifier(kind)
        if granted {
            return PermissionAccessibility(
                identifier: "permission.\(key).state",
                label: strings.text(permissionName(kind)),
                value: state)
        }
        let action = kind == .microphone && needsSettings ? "settings" : "allow"
        return PermissionAccessibility(
            identifier: "permission.\(key).\(action)",
            label: strings.copy(permissionAction(kind, needsSettings: needsSettings)),
            value: state)
    }
}

private func permissionName(_ kind: PermissionKind) -> Strings.Label {
    switch kind {
    case .microphone: .microphone
    case .accessibility: .accessibility
    case .inputMonitoring: .inputMonitoring
    }
}

private func permissionIdentifier(_ kind: PermissionKind) -> String {
    switch kind {
    case .microphone: "microphone"
    case .accessibility: "accessibility"
    case .inputMonitoring: "inputMonitoring"
    }
}

private func permissionAction(_ kind: PermissionKind, needsSettings: Bool) -> Copy {
    switch kind {
    case .microphone: needsSettings ? .openSettingsForMicrophone : .allowMicrophone
    case .accessibility: .allowAccessibility
    case .inputMonitoring: .allowInputMonitoring
    }
}
