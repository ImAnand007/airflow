import AirflowProtocol
import SwiftUI

/// The sheet a local or key-based provider opens to choose one of the models it lists.
struct LocalModelSheet: View {
    let guide: Guide
    let vendor: Vendor
    let select: (Account) -> Void
    let dismiss: () -> Void
    @Environment(\.colorScheme) private var scheme

    private var strings: Strings { guide.strings }
    private var activeModel: String? { LocalModelSpec.activeModel(for: guide.selectedPlanner, vendor: vendor) }
    private var state: LocalModelSheetState {
        LocalModelSpec.state(isListing: guide.isListingModels(vendor.name),
                             listed: guide.models(for: vendor.name),
                             activeModel: activeModel, vendor: vendor)
    }

    var body: some View {
        VStack(alignment: .leading, spacing: Metrics.gap) {
            header
            if let activeModel { activeLine(activeModel) }
            content
            footer
        }
        .padding(Metrics.padding)
        .frame(width: Metrics.width)
        .task(id: vendor.name) { await guide.listModels(vendor: vendor.name) }
    }

    private var header: some View {
        HStack(spacing: Metrics.gap) {
            if let logo = ProviderDirectory.logoAccount(of: vendor) { ProviderLogo(account: logo) }
            Text(ProviderDirectory.name(of: vendor, strings: strings)).figtree(Metrics.titleSize, .semibold)
        }
    }

    private func activeLine(_ model: String) -> some View {
        HStack(spacing: Metrics.inlineGap) {
            Text(strings(LocalModelCopy.activeModel)).figtree(Design.TypeSize.caption, .medium)
                .foregroundStyle(Palette(scheme).muted)
            Text(verbatim: model).figtree(Design.TypeSize.detail, .medium)
                .lineLimit(1).truncationMode(.middle)
        }
    }

    @ViewBuilder private var content: some View {
        switch state {
        case .loading:
            HStack(spacing: Metrics.gap) {
                ProgressView().controlSize(.small)
                Text(strings(LocalModelCopy.loading)).figtree(Design.TypeSize.detail)
            }
            .frame(maxWidth: .infinity, minHeight: Metrics.stateHeight, alignment: .center)
        case .empty(let isLocal):
            FlowText(strings(LocalModelCopy.empty(isLocal: isLocal)), size: SettingsDesign.rowHint,
                     lineHeight: SettingsDesign.rowHintLineHeight)
                .foregroundStyle(Palette(scheme).muted)
                .frame(maxWidth: .infinity, minHeight: Metrics.stateHeight, alignment: .leading)
        case .models(let choices):
            modelList(choices)
        }
    }

    private func modelList(_ choices: [LocalModelChoice]) -> some View {
        let palette = Palette(scheme)
        let shape = RoundedRectangle(cornerRadius: SettingsDesign.cardRadius)

        return ScrollView(.vertical) {
            VStack(spacing: 0) {
                ForEach(Array(choices.enumerated()), id: \.element.id) { index, choice in
                    modelButton(choice, last: index == choices.count - 1)
                }
            }
        }
        .frame(maxHeight: Metrics.listHeight)
        .background(palette.paper.opacity(SettingsDesign.cardFill), in: shape)
        .overlay(shape.strokeBorder(palette.shade.opacity(SettingsDesign.cardBorder)))
    }

    private func modelButton(_ choice: LocalModelChoice, last: Bool) -> some View {
        let palette = Palette(scheme)

        return Button {
            choose(choice.id)
        } label: {
            HStack(spacing: Metrics.inlineGap) {
                Text(choice.id).figtree(SettingsDesign.rowTitle, .medium)
                    .lineLimit(1).truncationMode(.middle)
                if choice.isActive { StatusPill(strings(LocalModelCopy.active), tone: .accent) }
                Spacer(minLength: 0)
                IconView(.chevronRight, size: SettingsDesign.selectChevron, color: palette.muted)
            }
            .foregroundStyle(palette.ink)
            .padding(.horizontal, Metrics.rowInset).padding(.vertical, SettingsDesign.rowPadding)
            .frame(minHeight: SettingsDesign.compactRowHeight)
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .overlay(alignment: .bottom) {
            if !last { palette.shade.opacity(SettingsDesign.divider).frame(height: 1) }
        }
        .accessibilityLabel(choice.id)
    }

    private var footer: some View {
        HStack(spacing: Metrics.gap) {
            Button(strings.intelligence(.cancel), action: dismiss).buttonStyle(SoftButton())
            Spacer()
            if case .empty = state {
                Button(strings.text(.retry), action: retry)
                    .buttonStyle(Press(primary: true, height: SettingsDesign.buttonHeight))
                    .disabled(guide.isCoreLost)
            }
        }
    }

    private func retry() {
        Task { await guide.listModels(vendor: vendor.name) }
    }

    private func choose(_ model: String) {
        guard let account = LocalModelSpec.account(vendor: vendor.name, model: model) else { return }
        select(account)
        dismiss()
    }
}

private enum Metrics {
    static let width: CGFloat = 440
    static let gap: CGFloat = Design.Space.section
    static let inlineGap: CGFloat = Design.Space.actions
    static let titleSize: CGFloat = Design.TypeSize.tab
    static let padding: CGFloat = Design.Space.top
    static let stateHeight: CGFloat = 96
    static let listHeight: CGFloat = 280
    static let rowInset: CGFloat = 14
}
