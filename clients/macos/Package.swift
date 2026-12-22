// swift-tools-version: 6.0
import PackageDescription

let package = Package(
    name: "Airflow",
    platforms: [.macOS(.v14)],
    products: [
        .executable(name: "Airflow", targets: ["Airflow"]),
        .executable(name: "AirflowSnapshots", targets: ["AirflowSnapshots"]),
        .library(name: "AirflowProtocol", targets: ["AirflowProtocol"]),
        .library(name: "AirflowCore", targets: ["AirflowCore"]),
        .library(name: "AirflowSetup", targets: ["AirflowSetup"]),
        .library(name: "AirflowUI", targets: ["AirflowUI"]),
    ],
    targets: [
        .executableTarget(name: "Airflow", dependencies: ["AirflowCore", "AirflowProtocol", "AirflowUI", "AirflowSetup"]),
        .executableTarget(name: "AirflowSnapshots", dependencies: ["AirflowUI", "AirflowCore", "AirflowProtocol", "AirflowSetup"]),
        .target(name: "AirflowSetup"),
        .testTarget(name: "AirflowTests", dependencies: ["Airflow", "AirflowUI"]),
        .testTarget(name: "AirflowSetupTests", dependencies: ["AirflowSetup"]),
        .target(name: "AirflowProtocol"),
        .target(name: "AirflowCore", dependencies: ["AirflowProtocol"]),
        .target(
            name: "AirflowUI", dependencies: ["AirflowCore", "AirflowProtocol", "AirflowSetup"],
            resources: [.copy("../../Resources/Onboarding")]
        ),
        .testTarget(name: "AirflowUITests", dependencies: ["AirflowUI"]),
        .testTarget(name: "AirflowCoreTests", dependencies: ["AirflowCore"]),
        .testTarget(name: "AirflowProtocolTests", dependencies: ["AirflowProtocol"]),
    ],
    swiftLanguageModes: [.v6]
)
