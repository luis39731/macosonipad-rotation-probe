#!/usr/bin/env bash
# Compile and inspect only. Never launch either executable.
set -euo pipefail
cd "$(dirname "$0")/../source/rotation_control"
work="${RUNNER_TEMP:?}/rotation-app"
host="$work/Rotation Lock.app/Contents"
ext="$host/PlugIns/RotationLockControl.appex/Contents"
binary="$ext/MacOS/RotationLockControl"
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
  mkdir -p "$host/MacOS" "$host/Resources" "$ext/MacOS" "$ext/Resources"
  if [[ -z "$processor" ]]; then echo "::warning::Metadata processor unavailable"; exit 0; fi
  "$processor" --help > "$work/options" 2>&1 || true
  cat "$work/options"
  for opt in output toolchain-dir module-name sdk-root xcode-version platform-family deployment-target target-triple source-file-list swift-const-vals-list force binary-file bundle-identifier; do
    if supports "--$opt"; then echo "Listed: --$opt"; else echo "Unlisted: --$opt"; fi
  done
  ;;
host)
  cp HostInfo.plist "$host/Info.plist"
  xcrun swiftc -O -parse-as-library -target "$target" -sdk "$sdk" \
    -framework AppKit -framework WidgetKit -o "$host/MacOS/RotationLock" RotationLockHost.swift
  ;;
widget)
  cp ControlInfo.plist "$ext/Info.plist"
  printf '%s\n' '["AppIntent","SetValueIntent","AppEntity","AppEnum","AppShortcutsProvider","WidgetConfigurationIntent","ControlWidget"]' > "$work/protocols.txt"
  xcrun swiftc -O -c -parse-as-library -module-name RotationLockControl \
    -target "$target" -sdk "$sdk" -application-extension \
    -Xfrontend -const-gather-protocols-file -Xfrontend "$work/protocols.txt" \
    -Xfrontend -emit-const-values-path -Xfrontend "$work/RotationLockControl.swiftconstvalues" \
    -o "$work/RotationLockControl.o" RotationLockControl.swift
  test -s "$work/RotationLockControl.o"
  xcrun lipo "$work/RotationLockControl.o" -verify_arch arm64
  ;;
link)
  xcrun swiftc -O -target "$target" -sdk "$sdk" -application-extension \
    -framework AppKit -framework Foundation -framework SwiftUI -framework WidgetKit \
    -framework AppIntents -Xlinker -e -Xlinker _NSExtensionMain \
    -o "$binary" "$work/RotationLockControl.o"
  xcrun lipo "$binary" -verify_arch arm64
  ;;
metadata)
  [[ -x "$processor" ]] || { echo "::error::Metadata processor unavailable"; exit 1; }
  test -n "$build"
  echo "App Intents processor using installed Xcode build $build"
  test -s "$work/RotationLockControl.swiftconstvalues" || {
    echo '::error::No Swift constant values available for extraction'; exit 1;
  }
  printf '%s\n' "$PWD/RotationLockControl.swift" > "$work/sources.txt"
  printf '%s\n' "$work/RotationLockControl.swiftconstvalues" > "$work/constvals.txt"
  args=(--output "$ext/Resources" --toolchain-dir "$toolchain" --module-name RotationLockControl
        --sdk-root "$sdk" --xcode-version "$build" --platform-family macOS
        --deployment-target 26.0 --target-triple "$target"
        --source-file-list "$work/sources.txt" --swift-const-vals-list "$work/constvals.txt")
  if supports --binary-file && [[ -s "$binary" ]]; then args+=(--binary-file "$binary"); fi
  if supports --bundle-identifier; then args+=(--bundle-identifier com.macosonipad.RotationLock.Control); fi
  if supports --force; then args+=(--force); fi
  printf '%q ' "${args[@]}"; echo
  "$processor" "${args[@]}"
  find "$ext/Resources" -type f -print
  test -s "$ext/Resources/Metadata.appintents/extract.actionsdata" || {
    echo '::error::Missing or empty App Intents extract.actionsdata'; exit 1;
  }
  ;;
validate)
  for bundle in "$host" "$ext"; do
    for resource in Assets.car AppIcon.icns; do
      path="$bundle/Resources/$resource"
      if [[ ! -s "$path" ]]; then
        echo "::warning::Icon processing unresolved. Missing or empty $path"
        echo "- Missing or empty: \`$path\` (icon processing omitted)" >> "$GITHUB_STEP_SUMMARY"
      fi
    done
  done
  if [[ ! -s "$ext/Resources/Metadata.appintents/extract.actionsdata" ]]; then
    echo '::warning::Extension App Intents metadata missing or empty'
    echo '- Missing or empty: Metadata.appintents/extract.actionsdata' >> "$GITHUB_STEP_SUMMARY"
  fi
  for bundle in "$host" "$ext"; do
    plist="$bundle/Info.plist"
    plutil -lint "$plist"
    exe="$bundle/MacOS/$(plutil -extract CFBundleExecutable raw "$plist")"
    test -x "$exe"
    file "$exe"
    xcrun lipo "$exe" -verify_arch arm64
    xcrun otool -L "$exe"
  done
  test "$(plutil -extract CFBundlePackageType raw "$host/Info.plist")" = APPL
  test "$(plutil -extract CFBundlePackageType raw "$ext/Info.plist")" = 'XPC!'
  test "$(plutil -extract CFBundleIdentifier raw "$ext/Info.plist")" = "$(plutil -extract CFBundleIdentifier raw "$host/Info.plist").Control"
  test "$(plutil -extract NSExtension.NSExtensionPointIdentifier raw "$ext/Info.plist")" = com.apple.widgetkit-extension
  echo 'Host and extension structural checks passed.'
  ;;
*) exit 2 ;;
esac
