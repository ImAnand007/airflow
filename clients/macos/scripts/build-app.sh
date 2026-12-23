#!/bin/sh
set -eu

development=0
defer_signing=0
for argument in "$@"; do
    case "$argument" in
        --development) development=1 ;;
        --defer-signing) defer_signing=1 ;;
        *)
            echo "unknown argument: $argument" >&2
            exit 2
            ;;
    esac
done

cd "$(dirname "$0")/.."
if [ "$development" -eq 1 ]; then
    swift build -c release --product Airflow --scratch-path build/development/swift -Xswiftc -DAIRFLOW_DEVELOPMENT
    bin=$(swift build -c release --product Airflow --scratch-path build/development/swift \
        -Xswiftc -DAIRFLOW_DEVELOPMENT --show-bin-path)
    bundle=build/development/Airflow.app
    bundle_identifier=app.airflow.mac.dev
else
    swift build -c release --product Airflow
    bin=$(swift build -c release --show-bin-path)
    bundle=build/Airflow.app
    bundle_identifier=app.airflow.mac
fi
mkdir -p "$bundle/Contents/MacOS" "$bundle/Contents/Resources"
cp -R Resources/Providers Resources/Fonts Resources/Onboarding Resources/AppIcon.icns "$bundle/Contents/Resources/"
cp ../../data/model_menu.json "$bundle/Contents/Resources/model_menu.json"
cp ../../NOTICE ../../LICENSE "$bundle/Contents/Resources/"
install -m 755 "$bin/Airflow" "$bundle/Contents/MacOS/Airflow"
if [ "$development" -eq 0 ]; then
    python3 ../../tools/packaging/stripping.py "$bundle/Contents/MacOS/Airflow" ../..
fi

cat > "$bundle/Contents/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>CFBundleExecutable</key><string>Airflow</string>
    <key>CFBundleIdentifier</key><string>$bundle_identifier</string>
    <key>CFBundleURLTypes</key>
    <array><dict>
        <key>CFBundleURLName</key><string>$bundle_identifier.authorization</string>
        <key>CFBundleURLSchemes</key><array><string>airflow</string></array>
    </dict></array>
    <key>CFBundleName</key><string>Airflow</string>
    <key>CFBundleDisplayName</key><string>Airflow</string>
    <key>CFBundleIconFile</key><string>AppIcon.icns</string>
    <key>CFBundlePackageType</key><string>APPL</string>
    <key>CFBundleShortVersionString</key><string>0.2.0</string>
    <key>CFBundleVersion</key><string>1</string>
    <key>LSMinimumSystemVersion</key><string>14.0</string>
    <key>LSUIElement</key><true/>
    <key>NSMicrophoneUsageDescription</key>
    <string>Airflow listens to what you ask it to do. The audio is transcribed on this Mac, and goes to your provider only in a live conversation.</string>
    <key>NSAppleEventsUsageDescription</key>
    <string>Airflow asks your browser to go to the page you name, in the tab that is open.</string>
    <key>NSSpeechRecognitionUsageDescription</key>
    <string>Airflow transcribes your voice on this Mac.</string>
</dict>
</plist>
PLIST

if [ "$development" -eq 1 ]; then
    if [ "$defer_signing" -eq 0 ]; then
        /usr/bin/codesign --force --sign - "$bundle"
        /usr/bin/codesign --verify --strict "$bundle"
    fi
elif [ "$defer_signing" -eq 0 ]; then
    python3 ../../tools/packaging/signing.py
fi
