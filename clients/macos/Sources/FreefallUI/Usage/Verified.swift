import SwiftUI

struct VerifiedRoute: Sendable, Hashable {
    let category: UsageLabel
    let model: String
    let succeeded: Int
    let attempts: Int
}

struct VerifiedResults: View {
    let strings: Strings
    let routes: [VerifiedRoute]

    var body: some View {
        if !routes.isEmpty {
            DisclosureGroup(strings.usage(.verified)) {
                ForEach(routes, id: \.self) { route in
                    HStack {
                        VStack(alignment: .leading) {
                            Text(strings.usage(route.category))
                            Text(verbatim: route.model).foregroundStyle(.secondary)
                        }
                        Spacer()
                        Text(verbatim: "\(route.succeeded)/\(route.attempts)").monospacedDigit()
                    }.padding(.vertical, Design.Space.caption)
                }
            }.figtree(Design.TypeSize.row)
        }
    }
}
