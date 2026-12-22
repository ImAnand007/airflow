enum ProviderDisconnectFailure: Equatable {
    case keychain, failed, policy

    init(_ error: Error) {
        let isKeychain = (error as? ConnectionError) == .keychainFailure
        self = isKeychain ? .keychain : .failed
    }

    /// The localized notice shown when a disconnect fails.
    func text(_ strings: Strings) -> String {
        switch self {
        case .keychain:
            strings(Phrase("Couldn’t remove this key from Keychain. Try again.",
                           "No se pudo quitar esta clave del llavero. Volvé a intentar."))
        case .failed:
            strings(Phrase("Couldn’t disconnect from the provider. Try again.",
                           "No se pudo desconectar del proveedor. Volvé a intentar."))
        case .policy:
            strings(Phrase("Couldn’t update the saved planner settings. Review the Account page.",
                           "No se pudo actualizar la configuración guardada del planificador. "
                               + "Revisá la página Cuenta."))
        }
    }
}
