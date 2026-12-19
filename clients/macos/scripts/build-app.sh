#!/bin/sh
set -eu

cd "$(dirname "$0")/.."
swift build -c release --product Freefall
bin=$(swift build -c release --show-bin-path)
bundle=build/Freefall.app
mkdir -p "$bundle/Contents/MacOS" "$bundle/Contents/Resources"
cp -R Resources/Providers Resources/Fonts Resources/Onboarding Resources/AppIcon.icns "$bundle/Contents/Resources/"
install -m 755 "$bin/Freefall" "$bundle/Contents/MacOS/Freefall"

cat > "$bundle/Contents/Info.plist" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>CFBundleExecutable</key><string>Freefall</string>
    <key>CFBundleIdentifier</key><string>app.freefall.mac</string>
    <key>CFBundleURLTypes</key>
    <array><dict>
        <key>CFBundleURLName</key><string>app.freefall.mac.authorization</string>
        <key>CFBundleURLSchemes</key><array><string>freefall</string></array>
    </dict></array>
    <key>CFBundleName</key><string>Freefall</string>
    <key>CFBundleDisplayName</key><string>Freefall</string>
    <key>CFBundleIconFile</key><string>AppIcon.icns</string>
    <key>CFBundlePackageType</key><string>APPL</string>
    <key>CFBundleShortVersionString</key><string>0.2.0</string>
    <key>CFBundleVersion</key><string>1</string>
    <key>LSMinimumSystemVersion</key><string>14.0</string>
    <key>LSUIElement</key><true/>
    <key>NSMicrophoneUsageDescription</key>
    <string>Freefall listens to what you ask it to do. The audio is transcribed on this Mac and never leaves it.</string>
    <key>NSAppleEventsUsageDescription</key>
    <string>Freefall asks your browser to go to the page you name, in the tab that is open.</string>
    <key>NSSpeechRecognitionUsageDescription</key>
    <string>Freefall transcribes your voice on this Mac.</string>
</dict>
</plist>
PLIST

if [ "${1:-}" != "--defer-signing" ]; then
    python3 ../../tools/packaging/signing.py
fi
