import FreefallProtocol

struct LocalModelChoice: Equatable, Identifiable, Sendable {
    let id: String
    let isActive: Bool
}

enum LocalModelSheetState: Equatable, Sendable {
    case loading
    case models([LocalModelChoice])
    case empty(isLocal: Bool)
}

/// Runs the vendor spec rules from `runtime/providers/spec.py` and the model id rules from the catalog.
enum LocalModelSpec {
    static let maximumLength = 200
    private static let lowercase = Set("abcdefghijklmnopqrstuvwxyz")
    private static let uppercase = Set("ABCDEFGHIJKLMNOPQRSTUVWXYZ")
    private static let digits = Set("0123456789")
    private static let vendorLeading = lowercase.union(digits)
    private static let vendorBody = vendorLeading.union("_-")
    private static let modelLeading = uppercase.union(lowercase).union(digits)
    private static let modelBody = modelLeading.union("._:/-")

    /// Whether the vendor matches the spec pattern and is a vendor this client knows.
    static func isValidVendor(_ vendor: String) -> Bool {
        guard let first = vendor.first, vendorLeading.contains(first) else { return false }
        guard vendor.allSatisfy({ vendorBody.contains($0) }) else { return false }
        return VendorRegistry.vendor(named: vendor) != nil
    }

    /// Whether the model id keeps the spec pattern and has no parent segment.
    static func isValidModel(_ model: String) -> Bool {
        guard let first = model.first, modelLeading.contains(first) else { return false }
        guard !model.contains("..") else { return false }
        return model.allSatisfy { modelBody.contains($0) }
    }

    /// Whether a vendor:model pair is accepted, including the full spec length.
    static func isValid(vendor: String, model: String) -> Bool {
        guard isValidVendor(vendor), isValidModel(model) else { return false }
        return "\(vendor):\(model)".count <= maximumLength
    }

    /// The explicit account for a model, preserving the model tag and case.
    static func account(vendor: String, model: String) -> Account? {
        guard isValid(vendor: vendor, model: model) else { return nil }
        return Account("\(vendor):\(model)")
    }

    /// The model part of the active account when it belongs to the given vendor.
    static func activeModel(for account: Account, vendor: Vendor) -> String? {
        let parts = account.rawValue.split(separator: ":", maxSplits: 1, omittingEmptySubsequences: false)
        guard parts.count == 2, matchesVendor(String(parts[0]), vendor: vendor) else { return nil }
        let model = String(parts[1])
        return model.isEmpty ? nil : model
    }

    private static func matchesVendor(_ tag: String, vendor: Vendor) -> Bool {
        let account = VendorRegistry.vendor(named: vendor.name)?.account ?? vendor.name
        if tag == vendor.name || tag == account { return true }
        guard let known = VendorRegistry.vendor(named: tag) else { return false }
        return known.account == account || known.name == vendor.name
    }

    /// The listed models plus the active model, validated, deduplicated and in source order.
    static func choices(listed: [String], activeModel: String?, vendor: Vendor) -> [LocalModelChoice] {
        var seen = Set<String>()
        var ids = uniqueValid(listed, vendor: vendor, seen: &seen)
        if !ids.isEmpty, let activeModel, isValid(vendor: vendor.name, model: activeModel),
           seen.insert(activeModel).inserted {
            ids.append(activeModel)
        }
        return ids.map { LocalModelChoice(id: $0, isActive: $0 == activeModel) }
    }

    private static func uniqueValid(_ models: [String], vendor: Vendor, seen: inout Set<String>) -> [String] {
        var ids: [String] = []
        for model in models {
            guard isValid(vendor: vendor.name, model: model), seen.insert(model).inserted else { continue }
            ids.append(model)
        }
        return ids
    }

    /// The sheet state for a pending listing, valid model choices or its actionable empty state.
    static func state(isListing: Bool, listed: [String], activeModel: String?, vendor: Vendor) -> LocalModelSheetState {
        if isListing { return .loading }
        let choices = choices(listed: listed, activeModel: activeModel, vendor: vendor)
        return choices.isEmpty ? .empty(isLocal: vendor.local) : .models(choices)
    }
}

enum LocalModelCopy {
    static let loading = Phrase("Loading models…", "Cargando modelos…")
    static let active = Phrase("Active", "Activo")
    static let activeModel = Phrase("Active model", "Modelo activo")
    static let localEmpty = Phrase(
        "Couldn’t list models. Start the server on this Mac, load a model, and retry.",
        "No se pudieron listar los modelos. Iniciá el servidor en esta Mac, cargá un modelo y reintentá.")
    static let remoteEmpty = Phrase(
        "Couldn’t list models. Check your saved key and model access at the provider, then retry.",
        "No se pudieron listar los modelos. Revisá tu clave guardada y el acceso a modelos del proveedor, "
            + "y reintentá.")

    static func empty(isLocal: Bool) -> Phrase {
        isLocal ? localEmpty : remoteEmpty
    }
}
