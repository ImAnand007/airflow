/// The file learned skills are written to or taken from.
public struct SharedFile: Codable, Equatable, Sendable {
    /// Absolute path of the file.
    public let path: String

    /// Names the file.
    public init(path: String) { self.path = path }
}

/// What was learned, how many skills came with Freefall apart from it, and how much an export or an import moved.
public struct Learned: Codable, Equatable, Sendable {
    /// How many skills were learned in one app.
    public struct App: Codable, Equatable, Sendable {
        /// The app's name.
        public let name: String
        /// Skills that can run in it.
        public let skills: Int

        /// Counts the skills of one app.
        public init(name: String, skills: Int) {
            self.name = name
            self.skills = skills
        }
    }

    /// Where the core keeps what it learned.
    public let file: String
    /// The apps with a skill, the one with more of them first.
    public let apps: [App]
    /// Skills that came with Freefall and can run here, absent when the core does not count them.
    public let shipped: Int?
    /// Skills an export wrote or an import added, absent when they were only listed.
    public let shared: Int?

    /// Describes what is known now.
    public init(file: String, apps: [App], shipped: Int? = nil, shared: Int? = nil) {
        self.file = file
        self.apps = apps
        self.shipped = shipped
        self.shared = shared
    }
}
