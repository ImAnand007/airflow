package struct ModelRow {
    let title: String
    let size: String
    let installed: Bool
    package init(_ title: String, size: String, installed: Bool) {
        self.title = title
        self.size = size
        self.installed = installed
    }
}
