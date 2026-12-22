import Foundation
import FreefallUI

protocol FlagStore: AnyObject {
    func bool(forKey key: String) -> Bool
    func set(_ isOn: Bool, forKey key: String)
}

extension UserDefaults: FlagStore {}

/// Remembers whether the person already closed the guide, which macOS can interrupt to apply a permission.
@MainActor struct WelcomeRecord {
    let flags: any FlagStore
    private let key = "FreefallDidShowSetup"

    init(flags: any FlagStore) { self.flags = flags }

    /// Show the guide until the person closes it once, and again while a permission is missing.
    func open(for guide: Guide, show: () -> Void) {
        guard guide.needsWelcome(previouslyShown: flags.bool(forKey: key)) else { return }
        show()
    }

    /// The person left the guide.
    func close() {
        flags.set(true, forKey: key)
    }
}
