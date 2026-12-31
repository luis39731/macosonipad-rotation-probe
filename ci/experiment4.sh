#!/usr/bin/env bash
# Compile and inspect only. Never launch either executable.
set -euo pipefail
cd "$(dirname "$0")/../source/flashlight_control"
work="${RUNNER_TEMP:?}/experiment4"
host="$work/Flashlight.app/Contents"
ext="$host/PlugIns/FlashlightControl.appex/Contents"
binary="$ext/MacOS/FlashlightControl"
keyboard="$work/Keyboard.app/Contents"
target=arm64-apple-macosx26.0
sdk=$(xcrun --sdk macosx --show-sdk-path)
processor=$(xcrun --find appintentsmetadataprocessor 2>/dev/null || true)
build=$(xcodebuild -version | awk '/^Build version / {print $3}')
toolchain=$(dirname "$(dirname "$(dirname "$(xcrun --find swiftc)")")")
supports() { grep -Eq -- "(^|[[:space:],])$1([[:space:]=,]|$)" "$work/options"; }

case "${1:?stage}" in
inspect)
  test "$(uname -m)" = arm64
  xcodebuild -version
  test "$(xcodebuild -version | head -1)" = 'Xcode 26.5'
  test "$(xcrun --sdk macosx --show-sdk-version)" = 26.5
  test -n "$build"
  echo "SDK $sdk / Xcode build $build / processor $processor"
  mkdir -p "$keyboard/MacOS" "$keyboard/Resources" "$work/objects"
  mkdir -p "$host/MacOS" "$host/Resources" "$ext/MacOS" "$ext/Resources"
  cp HostInfo.plist "$host/Info.plist"
  cp ControlInfo.plist "$ext/Info.plist"
  cp ../keyboard/Info.plist "$keyboard/Info.plist"
  if [[ -z "$processor" ]]; then echo "::warning::Metadata processor unavailable"; exit 0; fi
  "$processor" --help > "$work/options" 2>&1 || true
  cat "$work/options"
  for opt in output toolchain-dir module-name sdk-root xcode-version platform-family deployment-target target-triple source-file-list swift-const-vals-list force binary-file bundle-identifier; do
    if supports "--$opt"; then echo "Listed: --$opt"; else echo "Unlisted: --$opt"; fi
  done
  ;;
host)
  xcrun swiftc -O -parse-as-library -target "$target" -sdk "$sdk" \
    -framework AppKit -framework WidgetKit -o "$host/MacOS/Flashlight" FlashlightHost.swift
  ;;
widget)
  printf '%s\n' '["AppIntent","SetValueIntent","AppEntity","AppEnum","AppShortcutsProvider","WidgetConfigurationIntent","ControlWidget"]' > "$work/protocols.txt"
  xcrun swiftc -O -c -parse-as-library -module-name FlashlightControl \
    -target "$target" -sdk "$sdk" -application-extension \
    -Xfrontend -const-gather-protocols-file -Xfrontend "$work/protocols.txt" \
    -Xfrontend -emit-const-values-path -Xfrontend "$work/FlashlightControl.swiftconstvalues" \
    -o "$work/FlashlightControl.o" FlashlightControl.swift
  test -s "$work/FlashlightControl.o"
  xcrun lipo "$work/FlashlightControl.o" -verify_arch arm64
  ;;
link)
  xcrun swiftc -O -target "$target" -sdk "$sdk" -application-extension \
    -framework AppKit -framework Foundation -framework SwiftUI -framework WidgetKit \
    -framework AppIntents -Xlinker -e -Xlinker _NSExtensionMain \
    -o "$binary" "$work/FlashlightControl.o"
  xcrun lipo "$binary" -verify_arch arm64
  ;;
metadata)
  [[ -x "$processor" ]] || { echo "::error::Metadata processor unavailable"; exit 1; }
  test -n "$build"
  echo "App Intents processor using installed Xcode build $build"
  test -s "$work/FlashlightControl.swiftconstvalues" || {
    echo '::error::No Swift constant values available for extraction'; exit 1;
  }
  printf '%s\n' "$PWD/FlashlightControl.swift" > "$work/sources.txt"
  printf '%s\n' "$work/FlashlightControl.swiftconstvalues" > "$work/constvals.txt"
  args=(--output "$ext/Resources" --toolchain-dir "$toolchain" --module-name FlashlightControl
        --sdk-root "$sdk" --xcode-version "$build" --platform-family macOS
        --deployment-target 26.0 --target-triple "$target"
        --source-file-list "$work/sources.txt" --swift-const-vals-list "$work/constvals.txt")
  if supports --binary-file && [[ -s "$binary" ]]; then args+=(--binary-file "$binary"); fi
  if supports --bundle-identifier; then args+=(--bundle-identifier com.macosonipad.Flashlight.Control); fi
  if supports --force; then args+=(--force); fi
  printf '%q ' "${args[@]}"; echo
  "$processor" "${args[@]}"
  find "$ext/Resources" -type f -print
  test -s "$ext/Resources/Metadata.appintents/extract.actionsdata" || {
    echo '::error::Missing or empty App Intents extract.actionsdata'; exit 1;
  }
  ;;
keyboard)
  cd ../keyboard
  frameworks="$sdk/System/iOSSupport/System/Library/Frameworks"
  failed=0
  for src in TK*.m; do
    echo "Compiling $src"
    if ! xcrun clang -target arm64-apple-ios18.0-macabi -isysroot "$sdk" \
        -iframework "$frameworks" -F "$frameworks" -O2 -Wall -Wextra \
        -Wno-unused-parameter -fobjc-arc -c "$src" -o "$work/objects/${src%.m}.o"; then
      echo "::error::Catalyst compilation failed for $src"
      failed=1
    fi
  done
  test "$failed" = 0
  ;;
catalyst)
  xcrun clang -target arm64-apple-ios18.0-macabi -isysroot "$sdk" \
    -F "$sdk/System/iOSSupport/System/Library/Frameworks" -fobjc-arc \
    "$work"/objects/TK*.o -framework UIKit -framework Foundation \
    -framework CoreGraphics -framework ApplicationServices -framework QuartzCore \
    -framework IOKit -o "$keyboard/MacOS/Keyboard"
  xcrun lipo "$keyboard/MacOS/Keyboard" -verify_arch arm64
  xcrun vtool -show-build "$keyboard/MacOS/Keyboard" | tee "$work/platform.txt"
  grep -q MACCATALYST "$work/platform.txt"
  ;;
resources)
  for bundle in "$host" "$ext" "$keyboard"; do
    for resource in Assets.car AppIcon.icns; do
      if [[ ! -s "$bundle/Resources/$resource" ]]; then
        echo "::warning::Missing $bundle/Resources/$resource (icon processing omitted)"
        echo "- Missing: ${bundle#"$work"/}/Resources/$resource" >> "$GITHUB_STEP_SUMMARY"
      fi
    done
  done
  if [[ ! -s "$ext/Resources/Metadata.appintents/extract.actionsdata" ]]; then
    echo "::warning::Flashlight App Intents metadata missing or empty"
    echo "- Missing or empty: Flashlight Metadata.appintents/extract.actionsdata" >> "$GITHUB_STEP_SUMMARY"
  fi
  ;;
check_host|check_widget|check_keyboard)
  kind=APPL
  case "$1" in
    check_host) bundle="$host"; identifier=com.macosonipad.Flashlight ;;
    check_widget) bundle="$ext"; identifier=com.macosonipad.Flashlight.Control; kind='XPC!' ;;
    check_keyboard) bundle="$keyboard"; identifier=com.mac.touchkeyboard ;;
  esac
  plist="$bundle/Info.plist"
  plutil -lint "$plist"
  test "$(plutil -extract CFBundleIdentifier raw "$plist")" = "$identifier"
  test "$(plutil -extract CFBundlePackageType raw "$plist")" = "$kind"
  if [[ "$1" == check_widget ]]; then
    test "$(plutil -extract NSExtension.NSExtensionPointIdentifier raw "$plist")" = com.apple.widgetkit-extension
  fi
  exe="$bundle/MacOS/$(plutil -extract CFBundleExecutable raw "$plist")"
  [[ -s "$exe" && -x "$exe" ]] || { echo "::error::Missing or invalid executable: $exe"; exit 1; }
  file "$exe"
  xcrun lipo "$exe" -verify_arch arm64
  xcrun otool -L "$exe"
  echo "$identifier structural checks passed"
  ;;
*) exit 2 ;;
esac
