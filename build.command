#!/bin/zsh
set -eu
cd "${0:A:h}"
app="日笺.app/Contents"
mkdir -p "$app/MacOS" "$app/Resources/web"
xcrun swiftc -O native/main.swift -o "$app/MacOS/Dayfolio"
cp web/* "$app/Resources/web/"
cp native/Dayfolio.icns "$app/Resources/"
cp native/Info.plist "$app/"
codesign --force --sign - "日笺.app"
