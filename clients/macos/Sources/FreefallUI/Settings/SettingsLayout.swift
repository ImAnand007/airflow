import SwiftUI

/// The title, the line under it and the sections of one settings page.
struct SettingsScaffold<Content: View>: View {
    let page: SettingsPage
    let strings: Strings
    @ViewBuilder let content: () -> Content
    @Environment(\.colorScheme) private var scheme
    @Environment(\.snapshot) private var snapshot

    init(_ page: SettingsPage, strings: Strings, @ViewBuilder content: @escaping () -> Content) {
        self.page = page
        self.strings = strings
        self.content = content
    }

    var body: some View {
        if snapshot { sections.padding(SettingsDesign.contentPadding) } else {
            ScrollView { sections.padding(SettingsDesign.contentPadding) }
        }
    }

    private var sections: some View {
        VStack(alignment: .leading, spacing: SettingsDesign.pageGap) {
            VStack(alignment: .leading, spacing: SettingsDesign.hintTop) {
                Text(strings(page.title)).figtree(SettingsDesign.titleSize, .semibold)
                    .tracking(SettingsDesign.titleSize * Design.largeTracking)
                    .accessibilityAddTraits(.isHeader)
                Text(strings(page.hint)).figtree(SettingsDesign.hintSize)
                    .lineHeight(SettingsDesign.hintLineHeight, size: SettingsDesign.hintSize)
                    .foregroundStyle(Palette(scheme).muted)
                    .frame(maxWidth: SettingsDesign.hintWidth, alignment: .leading)
            }
            content()
        }.frame(maxWidth: .infinity, alignment: .topLeading)
    }
}

/// A group of the page: an optional heading and what sits under it.
struct SettingsSection<Content: View>: View {
    let title: String?
    @ViewBuilder let content: () -> Content
    @Environment(\.colorScheme) private var scheme

    init(_ title: String? = nil, @ViewBuilder content: @escaping () -> Content) {
        self.title = title
        self.content = content
    }

    var body: some View {
        VStack(alignment: .leading, spacing: SettingsDesign.sectionGap) {
            if let title {
                Text(title).figtree(SettingsDesign.sectionSize, .semibold).foregroundStyle(Palette(scheme).copy)
                    .padding(.horizontal, SettingsDesign.sectionInset).accessibilityAddTraits(.isHeader)
            }
            content()
        }
    }
}

/// The white rounded surface rows sit on.
struct SettingsCard<Content: View>: View {
    @ViewBuilder let content: () -> Content
    @Environment(\.colorScheme) private var scheme

    init(@ViewBuilder content: @escaping () -> Content) { self.content = content }

    var body: some View {
        let palette = Palette(scheme)
        let shape = RoundedRectangle(cornerRadius: SettingsDesign.cardRadius)

        return VStack(alignment: .leading, spacing: 0, content: content)
            .padding(SettingsDesign.cardPadding).padding(SettingsDesign.border)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(palette.paper.opacity(SettingsDesign.cardFill), in: shape)
            .overlay(shape.strokeBorder(palette.shade.opacity(SettingsDesign.cardBorder)))
    }
}

/// One line of a card: what it is, a line of help and the control at its end.
struct SettingsRow<Trailing: View>: View {
    let title: String
    var hint = ""
    var compact = false
    var last = false
    @ViewBuilder let trailing: () -> Trailing
    @Environment(\.colorScheme) private var scheme

    init(_ title: String, hint: String = "", compact: Bool = false, last: Bool = false,
         @ViewBuilder trailing: @escaping () -> Trailing) {
        self.title = title
        self.hint = hint
        self.compact = compact
        self.last = last
        self.trailing = trailing
    }

    var body: some View {
        let palette = Palette(scheme)

        return HStack(spacing: SettingsDesign.rowGap) {
            VStack(alignment: .leading, spacing: SettingsDesign.rowHintTop) {
                Text(title).figtree(SettingsDesign.rowTitle, .medium)
                if !hint.isEmpty {
                    Text(hint).figtree(SettingsDesign.rowHint)
                        .lineHeight(SettingsDesign.rowHintLineHeight, size: SettingsDesign.rowHint)
                        .foregroundStyle(palette.muted).fixedSize(horizontal: false, vertical: true)
                }
            }.frame(maxWidth: .infinity, alignment: .leading)
            trailing()
        }
        .padding(.vertical, SettingsDesign.rowPadding).padding(.bottom, last ? 0 : SettingsDesign.border)
        .frame(minHeight: compact ? SettingsDesign.compactRowHeight : SettingsDesign.rowHeight)
        .overlay(alignment: .bottom) { palette.shade.opacity(last ? 0 : SettingsDesign.divider).frame(height: 1) }
    }
}
