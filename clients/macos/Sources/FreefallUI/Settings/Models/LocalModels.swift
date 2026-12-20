import Foundation
import FreefallSetup

/// One local model as the page lists it: what it is, its size and how it stands.
struct ModelEntry: Identifiable {
    enum Standing {
        case upToDate
        case working(String)
        case install
        case idle
    }

    let id: String
    let title: String
    let detail: String
    let standing: Standing
}

/// Reads the guide's samples or the setup manifest into the rows the page draws.
@MainActor
enum ModelEntries {
    /// The rows of the models card, from the samples or the setup manifest.
    static func entries(_ guide: Guide) -> [ModelEntry] {
        if let samples = guide.modelSamples {
            return samples.enumerated().map { index, row in sample(guide, index, row) }
        }
        return guide.setup.transfers.map { transfer(guide, $0) }
    }

    private static func sample(_ guide: Guide, _ index: Int, _ row: ModelRow) -> ModelEntry {
        let standing: ModelEntry.Standing = row.installed ? .upToDate : guide.setup.allDone ? .install : .idle
        return ModelEntry(id: "sample-\(index)", title: row.title, detail: row.size, standing: standing)
    }

    private static func transfer(_ guide: Guide, _ transfer: Transfer) -> ModelEntry {
        ModelEntry(
            id: transfer.item.id,
            title: guide.strings.title(transfer.item),
            detail: ByteCountFormatter.string(fromByteCount: transfer.item.bytes, countStyle: .file),
            standing: standing(guide, transfer))
    }

    private static func standing(_ guide: Guide, _ transfer: Transfer) -> ModelEntry.Standing {
        switch transfer.phase {
        case .done: return .upToDate
        case .downloading(let done, let total): return .working(percent(done, total))
        case .verifying: return .working(guide.strings.text(.verifying))
        case .unpacking: return .working(guide.strings.text(.unpacking))
        case .waiting where !transfer.item.required && guide.setup.allDone: return .install
        default: return .idle
        }
    }

    private static func percent(_ done: Int64, _ total: Int64) -> String {
        guard total > 0 else { return "0 %" }
        return "\(Int((Double(done) / Double(total) * 100).rounded())) %"
    }
}
