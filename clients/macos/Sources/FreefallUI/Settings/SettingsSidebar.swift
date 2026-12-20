import SwiftUI

/// The brand, the search field and the pages under their headings.
struct SettingsSidebar: View {
    @Bindable var guide: Guide
    @Environment(\.colorScheme) private var scheme
    @Environment(\.snapshot) private var snapshot
    private var palette: Palette { Palette(scheme) }
    private var strings: Strings { guide.strings }
    private static let searchLabel = Phrase("Search settings", "Buscar en ajustes")
    private static let navigationLabel = Phrase("Settings", "Ajustes")

    var body: some View {
        VStack(alignment: .leading, spacing: SettingsDesign.sidebarGap) {
            HStack(spacing: Design.Space.brand) {
                Logo(Design.brandWidth)
                Text(Design.brand).figtree(Design.TypeSize.lead, .semibold)
                    .tracking(Design.TypeSize.lead * Design.smallTracking)
            }.padding(SettingsDesign.brandPadding)
            search.padding(.bottom, SettingsDesign.searchBottom)
            ForEach(SettingsPage.Group.allCases, id: \.self) { group in
                let pages = group.pages.filter { $0.matches(guide.settingsSearch, strings: strings) }
                if !pages.isEmpty {
                    heading(group)
                    ForEach(pages, id: \.self, content: item)
                }
            }
            Spacer(minLength: 0)
        }
        .padding(SettingsDesign.sidebarPadding).padding(.trailing, SettingsDesign.border)
        .frame(width: SettingsDesign.sidebarWidth)
        .frame(maxHeight: .infinity, alignment: .top)
        .overlay(alignment: .trailing) { palette.shade.opacity(SettingsDesign.divider).frame(width: 1) }
        .accessibilityElement(children: .contain).accessibilityLabel(strings(Self.navigationLabel))
    }

    private var search: some View {
        HStack(spacing: Design.Space.actions) {
            IconView(.search, size: SettingsDesign.searchIcon, color: palette.muted)
            if snapshot {
                Text(strings(Self.searchLabel)).foregroundStyle(palette.muted)
            } else {
                TextField(strings(Self.searchLabel), text: $guide.settingsSearch).textFieldStyle(.plain)
                    .onSubmit(openFirstMatch)
            }
            Spacer(minLength: 0)
        }
        .figtree(Design.TypeSize.detail).padding(.horizontal, Design.Space.inline)
        .frame(height: SettingsDesign.searchHeight)
        .background(palette.shade.opacity(SettingsDesign.searchFill),
                    in: RoundedRectangle(cornerRadius: SettingsDesign.searchRadius))
    }

    private func heading(_ group: SettingsPage.Group) -> some View {
        Text(strings(group.title)).figtree(SettingsDesign.groupSize, .semibold).foregroundStyle(palette.muted)
            .padding(.horizontal, Design.Space.inline)
            .frame(height: SettingsDesign.groupHeight, alignment: .bottomLeading)
            .padding(.bottom, SettingsDesign.groupBottom)
            .accessibilityAddTraits(.isHeader)
    }

    private func item(_ page: SettingsPage) -> some View {
        let current = page == guide.page

        return Button { guide.page = page } label: {
            HStack(spacing: SettingsDesign.itemGap) {
                IconView(page.icon)
                Text(strings(page.title)).figtree(SettingsDesign.itemSize, current ? .semibold : .medium)
                Spacer(minLength: 0)
            }
            .padding(.horizontal, Design.Space.inline).frame(height: SettingsDesign.itemHeight)
            .background(palette.shade.opacity(current ? SettingsDesign.itemFill : 0),
                        in: RoundedRectangle(cornerRadius: SettingsDesign.itemRadius))
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain).accessibilityAddTraits(current ? .isSelected : [])
    }

    private func openFirstMatch() {
        let match = SettingsPage.allCases.first { $0.matches(guide.settingsSearch, strings: strings) }
        guard let match else { return }

        guide.page = match
    }
}
