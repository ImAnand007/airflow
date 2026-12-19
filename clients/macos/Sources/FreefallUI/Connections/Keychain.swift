import Foundation
import Security

package protocol KeychainStore: Sendable {
    /// Reads one password from a service and account, or returns nil when it is absent or unreadable.
    func read(service: String, account: String) -> String?

    /// Saves one password under a service and account, replacing an existing value.
    func save(service: String, account: String, value: String) throws

    /// Deletes one password from a service and account.
    func delete(service: String, account: String) throws
}

package enum KeychainServices: Sendable {
    package static let current = "freefall"
    package static let legacy = "che"
}

package struct SecurityKeychain: KeychainStore, Sendable {
    package init() {}

    package func read(service: String, account: String) -> String? {
        var query = baseQuery(service: service, account: account)
        query[kSecReturnData as String] = true
        query[kSecMatchLimit as String] = kSecMatchLimitOne

        var item: CFTypeRef?
        let status = SecItemCopyMatching(query as CFDictionary, &item)

        guard status == errSecSuccess, let data = item as? Data,
              let value = String(data: data, encoding: .utf8) else { return nil }

        let trimmed = value.trimmingCharacters(in: .whitespacesAndNewlines)

        return trimmed.isEmpty ? nil : trimmed
    }

    package func save(service: String, account: String, value: String) throws {
        let query = baseQuery(service: service, account: account)
        let attributes = [kSecValueData as String: Data(value.utf8)]
        let updateStatus = SecItemUpdate(query as CFDictionary, attributes as CFDictionary)

        if updateStatus == errSecSuccess { return }
        guard updateStatus == errSecItemNotFound else { throw ConnectionError.keychainFailure }

        var item = query
        item[kSecValueData as String] = Data(value.utf8)
        item[kSecAttrAccessible as String] = kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly
        let addStatus = SecItemAdd(item as CFDictionary, nil)

        guard addStatus == errSecSuccess else { throw ConnectionError.keychainFailure }
    }

    package func delete(service: String, account: String) throws {
        let status = SecItemDelete(baseQuery(service: service, account: account) as CFDictionary)

        guard status == errSecSuccess || status == errSecItemNotFound else {
            throw ConnectionError.keychainFailure
        }
    }

    private func baseQuery(service: String, account: String) -> [String: Any] {
        [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: service,
            kSecAttrAccount as String: account,
        ]
    }
}
