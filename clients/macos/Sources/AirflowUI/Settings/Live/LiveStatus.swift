import SwiftUI

struct LiveServiceNotice: View {
    let text: String
    let turnOn: String
    let action: (() -> Void)?

    var body: some View {
        LiveCallout(text: text) {
            if let action {
                Button(turnOn, action: action)
                    .buttonStyle(SoftButton(height: SettingsDesign.smallButtonHeight))
            }
        }
    }
}

struct LiveFailureNotice: View {
    let reason: String
    let retryTitle: String
    let providersTitle: String
    let offersProviders: Bool
    let canRetry: Bool
    let retry: () -> Void
    let openProviders: () -> Void

    var body: some View {
        LiveCallout(text: reason) {
            HStack(spacing: Metrics.buttonGap) {
                Button(retryTitle, action: retry)
                    .buttonStyle(SoftButton(height: SettingsDesign.smallButtonHeight))
                    .disabled(!canRetry)
                if offersProviders {
                    Button(providersTitle, action: openProviders)
                        .buttonStyle(SoftButton(height: SettingsDesign.smallButtonHeight))
                }
            }
        }
    }
}

struct LiveMissingKeyNotice: View {
    let reason: String
    let providersTitle: String
    let openProviders: () -> Void

    var body: some View {
        LiveCallout(text: reason) {
            Button(providersTitle, action: openProviders)
                .buttonStyle(SoftButton(height: SettingsDesign.smallButtonHeight))
        }
    }
}

private struct LiveCallout<Controls: View>: View {
    let text: String
    @ViewBuilder let controls: () -> Controls
    @Environment(\.colorScheme) private var scheme

    var body: some View {
        let ink = Palette(scheme).dark ? Color.yellow : SettingsDesign.caution

        return HStack(alignment: .top, spacing: SettingsDesign.noticeGap) {
            IconView(.warning, color: ink)
            VStack(alignment: .leading, spacing: Metrics.buttonGap) {
                FlowText(text, size: SettingsDesign.rowHint, lineHeight: SettingsDesign.hintLineHeight)
                controls()
            }
        }
        .foregroundStyle(ink)
        .padding(SettingsDesign.noticePadding)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(SettingsDesign.amber.opacity(SettingsDesign.noticeFill),
                    in: RoundedRectangle(cornerRadius: SettingsDesign.noticeRadius))
    }
}

private enum Metrics {
    static let buttonGap: CGFloat = 8
}
