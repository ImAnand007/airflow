import Foundation

/// The state the offline renderer shows on the about page: the version the app reads from its own bundle.
package struct AboutSample {
    package var version: String

    package init(version: String) {
        self.version = version
    }
}

/// The release of the running app, or an empty string when its bundle carries none.
enum AboutVersion {
    static var current: String {
        Bundle.main.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String ?? ""
    }
}
