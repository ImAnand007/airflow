import SwiftUI

private struct SnapshotKey: EnvironmentKey {
    static let defaultValue = false
}

extension EnvironmentValues {
    package var snapshot: Bool {
        get { self[SnapshotKey.self] }
        set { self[SnapshotKey.self] = newValue }
    }
}

package enum Design {
    enum TypeSize {
        static let address: CGFloat = 11.5
        static let eyebrow: CGFloat = 12
        static let caption: CGFloat = 12.5
        static let detail: CGFloat = 13
        static let row: CGFloat = 13.5
        static let body: CGFloat = 14
        static let permission: CGFloat = 14.5
        static let lead: CGFloat = 15
        static let example: CGFloat = 19
        static let product: CGFloat = 20
        static let tab: CGFloat = 22
        static let title: CGFloat = 28
    }

    enum Space {
        static let hairline: CGFloat = 1
        static let caption: CGFloat = 2
        static let segment: CGFloat = 3
        static let detail: CGFloat = 4
        static let compact: CGFloat = 6
        static let actions: CGFloat = 8
        static let brand: CGFloat = 9
        static let inline: CGFloat = 10
        static let steps: CGFloat = 11
        static let group: CGFloat = 12
        static let section: CGFloat = 14
        static let control: CGFloat = 16
        static let inset: CGFloat = 18
        static let primary: CGFloat = 20
        static let sidebar: CGFloat = 22
        static let strip: CGFloat = 24
        static let stage: CGFloat = 26
        static let demo: CGFloat = 28
        static let top: CGFloat = 30
        static let welcome: CGFloat = 34
        static let content: CGFloat = 36
    }

    enum Alpha {
        static let recessed = 0.045
        static let chip = 0.06
        static let divider = 0.07
        static let hairline = 0.08
        static let track = 0.10
        static let halo = 0.14
        static let border = 0.16
        static let off = 0.18
        static let pending = 0.20
        static let thumb = 0.30
        static let invitation = 0.35
        static let dimmed = 0.55
        static let button = 0.70
        static let field = 0.80
        static let example = 0.86
        static let key = 0.90
    }

    static let stageBottomInset: CGFloat = 64
    static let hintWidth: CGFloat = 200
    static let introHeight: CGFloat = 176
    static let stepDiameter: CGFloat = 7
    static let activeStepDiameter: CGFloat = 8
    static let keyShadowOffset: CGFloat = 3
    static let riseOffset: CGFloat = 8
    static let mockAddressHeight: CGFloat = 18
    static let mockBarHeight: CGFloat = 34
    static let mockLineHeight: CGFloat = 9
    static let mockSendRadius: CGFloat = 9
    static let mockHalo: CGFloat = 4
    static let progressWidth: CGFloat = 250
    static let progressHeight: CGFloat = 3
    static let segmentRadius: CGFloat = 8
    static let segmentHeight: CGFloat = 38
    static let compactButton: CGFloat = 40
    static let plannerHeight: CGFloat = 74
    static let settingHeight: CGFloat = 52
    static let chipHeight: CGFloat = 32
    static let aboutWidth: CGFloat = 420
    static let fieldWidth: CGFloat = 180
    static let menuRowHeight: CGFloat = 36
    static let toggleSize = CGSize(width: 38, height: 22)
    static let thumbDiameter: CGFloat = 18
    static let thumbShadow = (radius: 1.5, y: 1.0)
    static let demoShadow = (radius: 17.0, y: 14.0)
    static let exampleLines = (mail: [0.88, 0.64], page: [0.92, 0.78, 0.86], blank: [0.46, 0.82, 0.70])
    static let demoListeningWidth: CGFloat = 260
    static let liveListeningWidth: CGFloat = 380
    static let practiceQuestionWidth: CGFloat = 280
    static let questionWidth: CGFloat = 300
    static let logoWidth: CGFloat = 22
    static let brandWidth: CGFloat = 26
    static let menuLogo: CGFloat = 28
    static let aboutLogo: CGFloat = 72
    static let welcomeLogo: CGFloat = 96
    static let logoRatio: CGFloat = 44 / 64
    static let wordSpace: CGFloat = 3.5
    static let largeTracking = -0.02
    static let smallTracking = -0.01
    static let ink = color(0x1C1B1A)
    static let shade = color(0x1E1914)
    static let muted = color(0x5F5A54)
    static let copy = color(0x45413C)
    static let success = color(0x1F6B3A)
    static let failure = color(0xA3341B)
    package static let desk = color(0xF1EFEC)
    static let accent = color(0xE8742A)
    static let peach = color(0xFFC98F)
    static let orange = color(0xFF8A3D)
    static let rose = color(0xF58FB0)
    static let lavender = color(0xC4B5FD)
    static let progress = color(0xFFB36B)
    static let cloudStop = 0.55
    static let brand = "Freefall"
    static let family = "Figtree"
    package static let welcome = CGSize(width: 940, height: 588)
    package static let preferences = CGSize(width: 900, height: 600)
    static let sidebar: CGFloat = 208
    static let stage: CGFloat = 520
    static let panel: CGFloat = 340
    static let strip: CGFloat = 56
    static let control: CGFloat = 44
    static let pillRadius: CGFloat = 22
    package static let bubbleWidth: CGFloat = 252
    static let listeningWidth: CGFloat = 228
    static let panelRadius: CGFloat = 20
    static let buttonRadius: CGFloat = 12
    static let cardRadius: CGFloat = 14
    static let fieldRadius: CGFloat = 11
    static let keyRadius: CGFloat = 16
    static let stageRadius: CGFloat = 18
    static let keyHeight: CGFloat = 64
    static let keyWidth: CGFloat = 104
    static let stageCardWidth: CGFloat = 400
    static let stageCardHeight: CGFloat = 214
    static let keyInvitationSpread: CGFloat = 12
    static let iconSize: CGFloat = 18
    static let bubbleLineHeight = 1.35
    static let welcomeLineHeight = 1.55
    static let headingLineHeight = 1.15
    static let settingsLineHeight = 1.5
    static let glassTint = 0.64
    static let pillTint = 0.74
    static let glassBorder = 0.92
    static let pillBorder = 0.95
    static let outline: CGFloat = 0.5
    static let progressCurve = Animation.timingCurve(0.25, 0.1, 0.25, 1, duration: 0.5)
    static let toggleCurve = Animation.easeInOut(duration: 0.2)
    static let welcomeRadius: CGFloat = 26
    static let settingsRadius: CGFloat = 24
    static let glassShadow = (blur: 60.0, y: 24.0, alpha: 0.10)
    static let pillShadow = (blur: 30.0, y: 10.0, alpha: 0.12)
    static let wordDuration = 0.55
    static let wordInterval = 0.2
    static let demoInterval = 0.28
    static let maxSpeechWidth: CGFloat = 552
    static let speechLineHeight: CGFloat = TypeSize.body * bubbleLineHeight
    static let auraGradient = Gradient(stops: [
        .init(color: orange.opacity(0.62), location: 0),
        .init(color: rose.opacity(0.40), location: 0.52),
        .init(color: lavender.opacity(0.22), location: 0.78),
        .init(color: lavender.opacity(0), location: 1)
    ])
    static let wordLift: CGFloat = 10
    static let wordBlur: CGFloat = 3
    static let wordCurve = Animation.timingCurve(0.2, 0.7, 0.2, 1, duration: wordDuration)
    static let speakDuration = 2.8
    static let inviteDuration = 1.6
    static let rise = Animation.timingCurve(0.25, 0.1, 0.25, 1, duration: 0.45)
    static let clipFadeDuration = 0.2
    static let clipFade = Animation.easeInOut(duration: clipFadeDuration)
    static let auraWidth = 0.62
    static let auraHeight = 2.6
    static let auraBlur: CGFloat = 9
    static let levels: [(time: Double, scale: Double, opacity: Double)] = [
        (0, 0.22, 0.45), (0.12, 0.95, 0.9), (0.24, 0.5, 0.7), (0.4, 1.4, 1),
        (0.52, 0.8, 0.85), (0.66, 1.55, 1), (0.8, 0.6, 0.75), (1, 0.22, 0.45)
    ]
    package static let ringWidth: CGFloat = 1.5
    package static let arrowWidth: CGFloat = 2
    package static let stepCurrentWidth: CGFloat = 2.6
    package static let stepDimmedAlpha: CGFloat = 0.55
    package static let stepHighlightAlpha: CGFloat = 0.14
    package static let stepDimmedHighlightAlpha: CGFloat = 0.07
    static let arrowTip = CGPoint(x: 138, y: 12)
    static let arrowTail = CGPoint(x: 12, y: 98)
    static let arrowControls = (CGPoint(x: 40, y: 60), CGPoint(x: 90, y: 40))
    static let arrowEnd = CGPoint(x: 136, y: 14)
    static let arrowWings = (CGPoint(x: 118, y: 12), CGPoint(x: 132, y: 31))
    package static let halo: CGFloat = 5
    package static let ringRadius: CGFloat = 13
    package static let bottom: CGFloat = 96
    package static let labelRadius: CGFloat = 11
    package static let labelSize: CGFloat = 13.5
    package static let ringColor = NSColor(accent)
    package static let labelColor = NSColor(ink)
    package static let resources = Bundle.main.bundleURL.pathExtension == "app"
        ? Bundle.main.bundleURL.appending(path: "Contents/Resources")
        : URL(filePath: #filePath).deletingLastPathComponent().appending(path: "../../Resources").standardizedFileURL

    @discardableResult package static func registerFont() -> Bool {
        let font = resources.appending(path: "Fonts/Figtree-Variable.ttf")
        return CTFontManagerRegisterFontsForURL(font as CFURL, .process, nil)
    }

    static func color(_ rgb: Int) -> Color {
        Color(red: Double(rgb >> 16) / 255, green: Double(rgb >> 8 & 255) / 255, blue: Double(rgb & 255) / 255)
    }
}

struct Palette {
    let dark: Bool
    init(_ scheme: ColorScheme) { dark = scheme == .dark }
    var ink: Color { dark ? .white : Design.ink }
    var muted: Color { dark ? .white.opacity(0.78) : Design.muted }
    var copy: Color { dark ? .white.opacity(0.9) : Design.copy }
    var success: Color { dark ? .green : Design.success }
    var failure: Color { dark ? .red : Design.failure }
    var shade: Color { dark ? .white : Design.shade }
    var paper: Color { dark ? Color(white: 0.19) : .white }
}

extension View {
    func figtree(_ size: CGFloat = Design.TypeSize.body, _ weight: Font.Weight = .regular) -> some View {
        font(.custom(Design.family, fixedSize: size).weight(weight))
    }

    func lineHeight(_ multiplier: Double, size: CGFloat) -> some View {
        let extra = max(0, (multiplier - 1.2) * size)
        return lineSpacing(extra).padding(.vertical, extra / 2)
    }

    func glass(_ radius: CGFloat, pill: Bool = false) -> some View {
        modifier(Glass(radius: radius, pill: pill))
    }
}

private struct Glass: ViewModifier {
    let radius: CGFloat
    let pill: Bool
    @Environment(\.colorScheme) private var scheme

    func body(content: Content) -> some View {
        let palette = Palette(scheme)
        let shape = RoundedRectangle(cornerRadius: radius, style: .circular)
        let shadow = pill ? Design.pillShadow : Design.glassShadow
        return content.foregroundStyle(palette.ink).figtree().buttonStyle(.plain)
            .background(palette.paper.opacity(pill ? Design.pillTint : Design.glassTint))
            .background(.ultraThinMaterial).clipShape(shape)
            .overlay(shape.strokeBorder(.white.opacity(palette.dark ? 0.18 : pill ? Design.pillBorder : Design.glassBorder)))
            .overlay(shape.inset(by: -Design.outline / 2).stroke(Design.shade.opacity(shadow.alpha), lineWidth: Design.outline))
            .compositingGroup()
            .shadow(color: Design.shade.opacity(shadow.alpha), radius: shadow.blur / 2, y: shadow.y)
    }
}

struct Press: ButtonStyle {
    var primary = false
    var height = Design.control
    var width: CGFloat?
    @Environment(\.colorScheme) private var scheme

    func makeBody(configuration: Configuration) -> some View {
        let palette = Palette(scheme)
        let shape = RoundedRectangle(cornerRadius: Design.buttonRadius)
        return configuration.label.figtree(Design.TypeSize.body, primary ? .semibold : .medium)
            .padding(.horizontal, primary ? Design.Space.primary : Design.Space.control).frame(width: width, height: height)
            .foregroundStyle(primary ? palette.paper : palette.ink)
            .background(primary ? palette.ink : palette.paper.opacity(Design.Alpha.button), in: shape)
            .overlay(shape.strokeBorder(palette.shade.opacity(primary ? 0 : Design.Alpha.border)))
            .opacity(configuration.isPressed ? 0.7 : 1)
    }
}
