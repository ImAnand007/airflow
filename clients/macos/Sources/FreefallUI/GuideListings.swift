import FreefallCore

extension Guide {
    private var isCoreDisconnected: Bool {
        status.issue != nil || (status.state == .stopped && !status.isReady)
    }

    /// Model ids the core reported for one vendor, hidden while a fresh listing is pending.
    package func models(for vendor: String) -> [String] {
        guard !listingModels.contains(vendor), !isCoreDisconnected else { return [] }
        return status.modelsByVendor[vendor] ?? []
    }

    /// Store one vendor's API key in the core and keep no copy here.
    package func setKey(vendor: String, value: String) async {
        await session?.setKey(vendor: vendor, value: value)
    }

    /// Ask the core which models a vendor offers, once per selection while the answer is pending.
    package func listModels(vendor: String) async {
        guard let session, !listingModels.contains(vendor), !isCoreDisconnected else { return }

        listingModels.insert(vendor)
        listingRevisions[vendor] = status.modelListingRevision(for: vendor)
        guard await session.listModels(vendor: vendor) else {
            listingModels.remove(vendor)
            listingRevisions[vendor] = nil
            return
        }
    }

    /// Whether the core has yet to answer a model listing for the vendor.
    package func isListingModels(_ vendor: String) -> Bool {
        listingModels.contains(vendor)
    }

    func finishAnsweredListings(_ status: CoreStatus) {
        let answered = listingModels.filter { listingRevisions[$0] != status.modelListingRevision(for: $0) }

        for vendor in answered {
            listingModels.remove(vendor)
            listingRevisions[vendor] = nil
        }
    }

    func clearPendingListings() {
        listingModels.removeAll()
        listingRevisions.removeAll()
    }
}
