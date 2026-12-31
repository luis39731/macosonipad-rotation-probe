# Rotation Lock application probe

Manual workflow `.github/workflows/rotation-app.yml` runs one standard public macos-26 job using Xcode 26.5. The earlier widget workflow remains separate. This probe makes no disk images, installs or launches nothing, and uploads no artifacts.

The Swift files, icon assets, property lists and reference Makefile come unchanged from nfzerox/macOSOniPad commit bd2d1ca7792e66ca87cabf9893892ed1940e52bf under the included MIT license. The host contains Control Center preference management code. It is compiled only.

## Changes to the build recipe

- ci/application.sh reproduces the ordinary build steps in a fresh runner temporary directory. It does not call the combined upstream Makefile target. It omits ControlVisibilityFix.m, private entitlements, explicit signing and team ID modifications. No visibility, signing or runtime behavior is tested.
- The upstream processor command hardcodes 2700. This probe passes the build identifier from xcodebuild -version, logs the installed processor help, and tries the core arguments even if help is incomplete. Binary and bundle identity inputs and the optional force flag are used when listed. Missing metadata fails the job even if the processor returns success.
- A [26.5 SDK build log](https://developer.apple.com/forums/thread/826882) and [Chromium's build rules](https://chromium.googlesource.com/chromium/src/+/main/build/config/ios/rules.gni) support using the build identifier. They do not establish every option on the macOS runner. The first run will test that combination.
- The original plists already declare AppIcon. The probe lints the generated partial plist, checks both Assets.car files, and validates executable paths, ARM64 slices, package types, related identifiers and the WidgetKit extension point. It checks for nonempty Metadata.appintents/extract.actionsdata, without claiming semantic validation or installability.
