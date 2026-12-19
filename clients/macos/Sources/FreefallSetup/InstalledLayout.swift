import Darwin
import Foundation

enum InstalledLayout {
    private static let executableMask: mode_t = 0o111
    private static let modelPrefix = "models/"
    private static let slugFirstCharacters = Set("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789")
    private static let slugCharacters = slugFirstCharacters.union(Set("._+-"))

    static func accepts(_ destination: String, at folder: URL) -> Bool {
        guard let root = openRoot(folder) else { return false }
        defer { _ = close(root) }

        switch destination {
        case "core":
            return hasCoreLayout(root)
        case "runtime":
            return hasRuntimeLayout(root)
        case "models/selector", "models/prefilter":
            return hasModelFiles(root)
        case "models/stt":
            return hasModelFiles(root) && containsNonemptyRegularFile(root, ["packed.json"])
        default:
            return isValidOtherModelDestination(destination) && isNonemptyDirectory(root)
        }
    }

    private static func openRoot(_ folder: URL) -> Int32? {
        var info = stat()
        guard lstat(folder.path, &info) == 0, isDirectory(info) else { return nil }

        let descriptor = open(folder.path, O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC)
        guard descriptor >= 0 else { return nil }

        return descriptor
    }

    private static func hasCoreLayout(_ root: Int32) -> Bool {
        containsNonemptyRegularFile(root, ["VERSION"])
            && containsNonemptyRegularFile(root, ["data", "models.lock.json"])
            && containsNonemptyRegularFile(root, ["runtime", "server.py"])
    }

    private static func hasRuntimeLayout(_ root: Int32) -> Bool {
        guard let bin = openIntermediateDirectory(root, ["bin"]) else { return false }
        defer { _ = close(bin) }

        var info = stat()
        guard fstatat(bin, "python3", &info, AT_SYMLINK_NOFOLLOW) == 0 else { return false }
        if isExecutableNonemptyRegular(info) { return true }

        guard isSymbolicLink(info), let target = symbolicLinkTarget(parent: bin, name: "python3"),
              isSafeBasename(target) else {
            return false
        }

        return hasExecutableNonemptyRegularFile(parent: bin, name: target)
    }

    private static func hasModelFiles(_ root: Int32) -> Bool {
        containsNonemptyRegularFile(root, ["config.json"])
            && containsNonemptyRegularFile(root, ["model.safetensors"])
    }

    private static func containsNonemptyRegularFile(_ root: Int32, _ components: [String]) -> Bool {
        guard let parent = openParent(root, components) else { return false }
        defer { _ = close(parent.descriptor) }

        var info = stat()
        guard fstatat(parent.descriptor, parent.name, &info, AT_SYMLINK_NOFOLLOW) == 0 else { return false }

        return isRegular(info) && info.st_size > 0
    }

    private static func openParent(_ root: Int32, _ components: [String])
        -> (descriptor: Int32, name: String)? {
        guard !components.isEmpty, let name = components.last else { return nil }
        guard let descriptor = openIntermediateDirectory(root, Array(components.dropLast())) else { return nil }

        return (descriptor, name)
    }

    private static func openIntermediateDirectory(_ root: Int32, _ components: [String]) -> Int32? {
        var descriptor = dup(root)
        guard descriptor >= 0 else { return nil }

        for component in components {
            let next = openat(descriptor, component, O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC)
            _ = close(descriptor)
            guard next >= 0 else { return nil }
            descriptor = next
        }

        return descriptor
    }

    private static func hasExecutableNonemptyRegularFile(parent: Int32, name: String) -> Bool {
        var info = stat()
        guard fstatat(parent, name, &info, AT_SYMLINK_NOFOLLOW) == 0 else { return false }

        return isExecutableNonemptyRegular(info)
    }

    private static func symbolicLinkTarget(parent: Int32, name: String) -> String? {
        var buffer = [CChar](repeating: 0, count: Int(PATH_MAX))
        let length = buffer.withUnsafeMutableBufferPointer { pointer in
            readlinkat(parent, name, pointer.baseAddress, pointer.count)
        }
        guard length > 0, length < buffer.count else { return nil }

        let bytes = buffer.prefix(length).map { UInt8(bitPattern: $0) }
        return String(bytes: bytes, encoding: .utf8)
    }

    private static func isSafeBasename(_ name: String) -> Bool {
        !name.isEmpty && name != "." && name != ".." && !name.contains("/")
    }

    private static func isNonemptyDirectory(_ root: Int32) -> Bool {
        let duplicate = dup(root)
        guard duplicate >= 0 else { return false }
        guard let directory = fdopendir(duplicate) else {
            _ = close(duplicate)
            return false
        }
        defer { _ = closedir(directory) }

        while let entry = readdir(directory) {
            var nameBytes = entry.pointee.d_name
            let capacity = MemoryLayout.size(ofValue: nameBytes)
            let name = withUnsafePointer(to: &nameBytes) { pointer in
                pointer.withMemoryRebound(to: CChar.self, capacity: capacity) {
                    String(cString: $0)
                }
            }
            if name != "." && name != ".." { return true }
        }

        return false
    }

    private static func isValidOtherModelDestination(_ destination: String) -> Bool {
        guard destination.hasPrefix(modelPrefix) else { return false }
        let slug = destination.dropFirst(modelPrefix.count)
        guard let first = slug.first, slugFirstCharacters.contains(first) else { return false }

        return slug.allSatisfy { slugCharacters.contains($0) }
    }

    private static func isDirectory(_ info: stat) -> Bool {
        (info.st_mode & S_IFMT) == S_IFDIR
    }

    private static func isRegular(_ info: stat) -> Bool {
        (info.st_mode & S_IFMT) == S_IFREG
    }

    private static func isSymbolicLink(_ info: stat) -> Bool {
        (info.st_mode & S_IFMT) == S_IFLNK
    }

    private static func isExecutableNonemptyRegular(_ info: stat) -> Bool {
        isRegular(info) && info.st_size > 0 && (info.st_mode & executableMask) != 0
    }
}
