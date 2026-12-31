# Experiment 4 — Flashlight and Mac Catalyst keyboard

Manual workflow `.github/workflows/experiment4.yml` runs one standard public macos-26 job using Xcode 26.5. The only script is `ci/experiment4.sh`. All three bundle trees stay in runner temporary storage. No artifacts are published.

Swift, Objective-C, headers and plists are byte-identical copies from nfzerox/macOSOniPad commit bd2d1ca7792e66ca87cabf9893892ed1940e52bf under the included MIT license. The upstream Makefiles are references only. No sources or assets were edited.

## Diagnostic recipe differences

- Flashlight uses the macOS 26 deployment target, Swift module and framework flags from upstream. The extension omits the shared private visibility hook. The processor gets the installed Xcode build identifier, with optional flags selected from its usage text. Constant extraction can proceed despite link failure. A nonempty extract.actionsdata is required.
- The keyboard uses the upstream arm64 iOS 18 Mac Catalyst target, macOS SDK, iOSSupport search paths and six frameworks. Each .m is compiled separately so all errors are visible. Linking requires all nine compilations. The linked binary is inspected for ARM64 and the Mac Catalyst build platform.
- Original icon declarations remain in the plists. The diagnostic build omits icon compilation and lists absent Assets.car and AppIcon.icns separately from executable validation. No substitutes are generated.
- No entitlement files, team identifier edits, explicit signing, input monitoring, accessibility grants or app launches. The keyboard references dynamically loaded private frameworks including Mecabra and EmojiFoundation. A successful link cannot establish runtime availability or App Store eligibility.
- Structural checks run independently for each successfully linked binary. An absent App Intents payload fails metadata extraction separately. A green job covers diagnostics only.
