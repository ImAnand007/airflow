// swift-tools-version: 6.0
import PackageDescription

let package = Package(
    name: "Freefall",
    platforms: [.macOS(.v14)],
    products: [
        .executable(name: "Freefall", targets: ["Freefall"]),
        .executable(name: "FreefallSnapshots", targets: ["FreefallSnapshots"]),
        .library(name: "FreefallProtocol", targets: ["FreefallProtocol"]),
        .library(name: "FreefallCore", targets: ["FreefallCore"]),
        .library(name: "FreefallSetup", targets: ["FreefallSetup"]),
        .library(name: "FreefallUI", targets: ["FreefallUI"]),
    ],
    targets: [
        .executableTarget(name: "Freefall", dependencies: ["FreefallCore", "FreefallProtocol", "FreefallUI", "FreefallSetup"]),
        .executableTarget(name: "FreefallSnapshots", dependencies: ["FreefallUI", "FreefallCore", "FreefallProtocol", "FreefallSetup"]),
        .target(name: "FreefallSetup"),
        .testTarget(name: "FreefallTests", dependencies: ["Freefall", "FreefallUI"]),
        .testTarget(name: "FreefallSetupTests", dependencies: ["FreefallSetup"]),
        .target(name: "FreefallProtocol"),
        .target(name: "FreefallCore", dependencies: ["FreefallProtocol"]),
        .target(
            name: "FreefallUI", dependencies: ["FreefallCore", "FreefallProtocol", "FreefallSetup"],
            resources: [.copy("../../Resources/Onboarding")]
        ),
        .testTarget(name: "FreefallUITests", dependencies: ["FreefallUI"]),
        .testTarget(name: "FreefallCoreTests", dependencies: ["FreefallCore"]),
        .testTarget(name: "FreefallProtocolTests", dependencies: ["FreefallProtocol"]),
    ],
    swiftLanguageModes: [.v6]
)
