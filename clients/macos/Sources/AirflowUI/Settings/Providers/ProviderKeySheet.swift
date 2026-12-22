import AirflowProtocol
import SwiftUI

/// The sheet a key-based provider opens to paste and store its key.
struct ProviderKeySheet: View {
    let guide: Guide
    let vendor: Vendor
    let onSent: (() -> Void)?
    let dismiss: () -> Void
    @State private var entry = ""

    init(guide: Guide, vendor: Vendor, onSent: (() -> Void)? = nil, dismiss: @escaping () -> Void) {
        self.guide = guide
        self.vendor = vendor
        self.onSent = onSent
        self.dismiss = dismiss
    }

    private var strings: Strings { guide.strings }

    var body: some View {
        VStack(alignment: .leading, spacing: Metrics.gap) {
            HStack(spacing: Metrics.gap) {
                if let logo = ProviderDirectory.logoAccount(of: vendor) { ProviderLogo(account: logo) }
                Text(ProviderDirectory.name(of: vendor, strings: strings)).figtree(Metrics.titleSize, .semibold)
            }
            ProviderKeyField(strings: strings, entry: $entry, canSubmit: !guide.isCoreLost, submit: send)
            HStack {
                Spacer()
                Button(strings.intelligence(.cancel), action: dismiss).buttonStyle(SoftButton())
            }
        }
        .padding(Metrics.padding)
        .frame(width: Metrics.width)
    }

    private func send() {
        let value = entry
        entry = ""
        dismiss()
        Task {
            await guide.setKey(vendor: vendor.name, value: value)
            onSent?()
        }
    }
}

private enum Metrics {
    static let gap: CGFloat = Design.Space.section
    static let titleSize: CGFloat = Design.TypeSize.tab
    static let padding: CGFloat = Design.Space.top
    static let width: CGFloat = 440
}
