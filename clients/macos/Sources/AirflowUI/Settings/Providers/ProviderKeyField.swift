import SwiftUI

/// The key field a provider opens: paste a key and store it through the guide.
struct ProviderKeyField: View {
    let strings: Strings
    @Binding var entry: String
    let canSubmit: Bool
    let submit: () -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: Metrics.hintTop) {
            HStack(spacing: Metrics.gap) {
                SecureField(strings.intelligence(.key), text: $entry).textFieldStyle(.roundedBorder)
                Button(strings.intelligence(.verify), action: submit)
                    .buttonStyle(Press(primary: true, height: Design.compactButton))
                    .disabled(!canSubmit || isEmpty)
            }
            FlowText(strings.intelligence(.vendorKeyHint), size: Design.TypeSize.caption)
                .foregroundStyle(.secondary)
        }
    }

    private var isEmpty: Bool {
        entry.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
    }
}

private enum Metrics {
    static let gap: CGFloat = Design.Space.inline
    static let hintTop: CGFloat = Design.Space.caption
}
