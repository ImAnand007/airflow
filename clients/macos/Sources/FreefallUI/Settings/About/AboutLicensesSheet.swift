import SwiftUI

/// The notice and the license of the app, or where to read them when the bundle ships none.
struct AboutLicensesSheet: View {
    let strings: Strings
    let close: () -> Void
    @Environment(\.colorScheme) private var scheme
    @Environment(\.snapshot) private var snapshot
    @State private var docs = AboutDocs(documents: [])

    var body: some View {
        AboutSheetFrame(title: strings(AboutCopy.title), hint: strings(AboutCopy.hint),
                        close: strings(AboutCopy.close), height: Metrics.height, dismiss: close) {
            if docs.documents.isEmpty { repositoryNote } else { licenseTexts }
        }
        .onAppear { docs = AboutDocs.read() }
    }

    private var licenseTexts: some View {
        let palette = Palette(scheme)
        let shape = RoundedRectangle(cornerRadius: SettingsDesign.cardRadius)

        return Group {
            if snapshot { list } else { ScrollView { list } }
        }
        .background(palette.paper.opacity(SettingsDesign.cardFill), in: shape)
        .overlay(shape.strokeBorder(palette.shade.opacity(SettingsDesign.cardBorder)))
    }

    private var list: some View {
        let palette = Palette(scheme)

        return VStack(alignment: .leading, spacing: Metrics.documentGap) {
            ForEach(docs.documents) { document in
                VStack(alignment: .leading, spacing: Metrics.titleGap) {
                    Text(strings(document.title)).figtree(SettingsDesign.sectionSize, .semibold)
                        .foregroundStyle(palette.copy)
                    Text(verbatim: document.body).figtree(Metrics.documentSize)
                        .lineHeight(Metrics.documentLineHeight, size: Metrics.documentSize)
                        .foregroundStyle(palette.copy).fixedSize(horizontal: false, vertical: true)
                        .textSelection(.enabled)
                }
            }
        }
        .padding(Metrics.documentPadding)
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    private var repositoryNote: some View {
        let palette = Palette(scheme)

        return VStack(alignment: .leading, spacing: Metrics.noteGap) {
            Text(strings(AboutCopy.apache)).figtree(SettingsDesign.rowTitle, .semibold)
            Text(strings(AboutCopy.apacheHint)).figtree(SettingsDesign.rowHint)
                .lineHeight(SettingsDesign.rowHintLineHeight, size: SettingsDesign.rowHint)
                .foregroundStyle(palette.muted).fixedSize(horizontal: false, vertical: true)
            Link(Repository.address, destination: Repository.url)
                .figtree(SettingsDesign.rowHint, .medium).foregroundStyle(Design.accent)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }
}

private enum AboutCopy {
    static let title = Phrase("Licenses", "Licencias")
    static let hint = Phrase("What the app is built on and under which terms.",
                             "Sobre qué está construida la app y con qué condiciones.")
    static let close = Phrase("Close", "Cerrar")
    static let apache = Phrase("Apache License 2.0", "Apache License 2.0")
    static let apacheHint = Phrase(
        "Freefall is distributed under the Apache License 2.0. The notice and the full text live in the source repository.",
        "Freefall se distribuye con la licencia Apache 2.0. El aviso y el texto completo están en el repositorio del código.")
}

private enum Repository {
    static let address = "https://github.com/galfrevn/freefall"
    static let url = URL(string: address)!
}

private enum Metrics {
    static let height: CGFloat = 520
    static let documentGap: CGFloat = 18
    static let titleGap: CGFloat = 6
    static let documentSize: CGFloat = 12.5
    static let documentLineHeight = 1.5
    static let documentPadding: CGFloat = 16
    static let noteGap: CGFloat = 8
}
