import AirflowProtocol

/// The sheet the providers page has open.
enum ProviderPresentation: Identifiable {
    case connection(Account)
    case key(Vendor)
    case models(Vendor)

    var id: String {
        switch self {
        case .connection(let account): "connection:\(account.rawValue)"
        case .key(let vendor): "key:\(vendor.name)"
        case .models(let vendor): "models:\(vendor.name)"
        }
    }
}
