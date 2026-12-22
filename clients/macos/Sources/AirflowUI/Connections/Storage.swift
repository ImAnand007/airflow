import Foundation

package protocol ConnectionPreferences: Sendable {
    func bool(forKey key: String) -> Bool?
    func setBool(_ value: Bool?, forKey key: String)
    func string(forKey key: String) -> String?
    func setString(_ value: String?, forKey key: String)
}

package final class UserDefaultsConnectionPreferences: ConnectionPreferences, @unchecked Sendable {
    private let defaults: UserDefaults

    package init(defaults: UserDefaults = .standard) {
        self.defaults = defaults
    }

    package func bool(forKey key: String) -> Bool? {
        guard let number = defaults.object(forKey: key) as? NSNumber else { return nil }

        return number.boolValue
    }

    package func setBool(_ value: Bool?, forKey key: String) {
        guard let value else {
            defaults.removeObject(forKey: key)
            return
        }

        defaults.set(value, forKey: key)
    }

    package func string(forKey key: String) -> String? {
        defaults.string(forKey: key)
    }

    package func setString(_ value: String?, forKey key: String) {
        guard let value else {
            defaults.removeObject(forKey: key)
            return
        }

        defaults.set(value, forKey: key)
    }
}
