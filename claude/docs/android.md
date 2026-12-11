# Android app

Status (2026-12-01): **works on the user's phone against the real unit over
Wi-Fi**, through a Netgear Nighthawk M1 router: discovery, connect, mixer
mutes and the channel editor (connection.md §6). USB OTG is not tried yet. It
builds (debug APK, release APK and App Bundle), its JVM tests and Robolectric
UI tests pass, and Android lint is clean. Since 2026-12-01 the debug APK of version
1.0.0 is attached to the GitHub release `v1.0` ([release.md](release.md)).
Google Play (2026-12-05): the user's developer account is verified; the
listing assets (§4.1) and the privacy policy are ready and the upload key
exists (§4 step 1); the user wrote `keystore.properties` and the signed bundle
of 1.0.0 (`versionCode` 1) was built on the dev PC on 2026-12-05 and is in a
closed test with 12 testers (the user, 2026-12-11).
Renamed "Mere DSP" on 2026-12-11, version 1.0.1 (`versionCode` 2), not yet
built or uploaded (§4.3).

The app controls a DSP 206 from an Android phone over Wi-Fi (the unit's
Ethernet port on the same LAN) or over USB with an OTG adapter. The user's
test phone is a Motorola Moto G86 (Android 15 or later). The goal is to publish
it on Google Play.

## 1. Layout

```
android/                  Gradle project, independent of the Cargo workspace
  settings.gradle.kts     modules :core and :app
  gradle/libs.versions.toml
  core/                   pure Kotlin/JVM, no Android API
    src/main/kotlin/dsp206/proto/   port of crates/dsp206-proto
    src/main/kotlin/dsp206/link/    port of crates/dsp206-link (worker, TCP, HID, discovery, MockDevice)
    src/main/kotlin/dsp206/editor/  port of the GTK app's model, format, response and event handling
    src/test/kotlin/                JVM tests, including the real-device captures
  app/                    Android application (Jetpack Compose, Material 3)
    src/main/kotlin/io/github/flogfr/meredsp206/
      DspViewModel.kt     one Link at a time, Session, Compose state
      device/             LocalNetwork (Wi-Fi binding), UsbConnector (USB host)
      ui/                 screens: Device, Mixer, Channel, Presets, Log
    src/test/kotlin/      Robolectric UI tests (demo mode), screenshots
```

### 1.1 Why a Kotlin port and not the Rust crates

The protocol and link logic is ported to Kotlin instead of calling the Rust
crates through JNI. A plain Kotlin project opens and builds in Android Studio
without the NDK, Rust cross-compilers or `unsafe` FFI code (forbidden in the
workspace), and the app stays small (1.5 MB release APK). The cost is two
implementations of the protocol. These keep them in step:

- `core` mirrors the Rust modules and their tests one to one (same examples,
  same expected bytes).
- `CapturesTest.kt` replays the same `tools/re/captures/*.json` frames as
  `crates/dsp206-proto/tests/captures.rs`.
- `DocsSyncTest.kt` checks the command codes against `protocol.md`,
  `device-safety.md` and the Rust `ALL_CODES` / `READ_ONLY_CODES`.
- `tools/tests/test_android.py` checks the same codes, the USB IDs of the
  device filter and the French translation from `make check`, without a JDK.

**Any protocol change goes into both implementations in the same commit.**

### 1.2 Differences from the Rust code

- `Program` keeps the 928-byte block itself and reads every field at its
  documented offset (memory-map.md §2), instead of a struct. Conversion to and
  from bytes is lossless by construction; `copy()` makes snapshots for undo.
- `Link` takes any `Transport`: `TcpTransport` (socket from the Wi-Fi network's
  socket factory), `HidTransport` over a `HidPort` (64-byte reports, input cut
  by frame length, protocol.md §1.2) and `MockTransport` (in-process simulated
  unit, used by the demo mode and the tests).
- `Session` (core) is the GTK app's `App::poll`: it turns link events into
  model updates and typed notices; the app only formats them.
- `linkRequests()` ports the GTK link buttons (`set_link`).

## 2. Build and test

Requirements: JDK 17 or newer, the Android SDK with platform 37 and
build-tools 36 (Android Studio installs them). A JRE is not enough: Debian's
`openjdk-*-jre` packages have no `javac`, and Gradle then fails with "does not
provide the required capabilities: [JAVA_COMPILER]". The dev PC had only JREs
on 2026-12-05; install `openjdk-25-jdk-headless`, or point `JAVA_HOME` at
another JDK (PyCharm's `/var/opt/pycharm-2025.3.3/jbr`, JDK 21, works). It had
no Android SDK either: `android/local.properties` named `/home/flog/Android/Sdk`,
which did not exist. It was installed there the same day from Google's
command-line tools (`commandlinetools-linux-17093898_latest.zip`, SHA-1 checked
against `repository2-3.xml`), then `sdkmanager "platforms;android-37.0"
"build-tools;36.0.0" "platform-tools"`. Pass `--no-metrics` to `sdkmanager`:
it collects usage metrics otherwise. Versions: Gradle 9.9.1 (wrapper),
Android Gradle plugin 9.5.1 (built-in Kotlin), Kotlin 2.4.21, Compose BOM
2026.09.00.

| Command (from the repository root) | What it does | Needs the SDK |
|---|---|---|
| `make android-core` | `core` JVM tests | no |
| `make android-check` | `core` tests, Robolectric UI tests, Android lint | yes |
| `make android-apk` | debug APK in `android/app/build/outputs/apk/debug/` | yes |

The UI tests (`app/src/test/.../AppTest.kt`) start the demo, visit every
screen, mute and unmute a channel, and write screenshots to
`android/app/build/screenshots/`.

`.github/workflows/android.yml` runs the same checks on GitHub and keeps the
debug APK as a downloadable artifact.

SDK levels: `compileSdk` 37 (Compose 1.12 and core 1.19 require it), `targetSdk`
36, `minSdk` 26. `targetSdk` 37 (Android 17) turns on the local network
permission; raise it only after testing that on a phone. Google Play requires
`targetSdk` 36 for new apps and updates since 2026-08-31; the next step (37)
should come around the end of August 2027 [guess]: check the Play Console
before each release.

## 3. Behaviour on the phone

- **Network.** The app follows the Wi-Fi (or Ethernet) network with a
  `NetworkCallback` and creates the TCP socket from that network's socket
  factory, so it works on a Wi-Fi without internet access even when mobile
  data is on. Discovery sends the announce probe (protocol.md §1.1) to
  `255.255.255.255` and to the subnet broadcast address, from a socket bound to
  the same network. The rules of connection.md §2 apply unchanged: one
  connection, one request in flight, 800 ms timeout, coalescing, the `0x12`
  keepalive after 2 s of idle and `0x10` after an unanswered request, a 60 s
  countdown after a network session ends, and a warning when connecting earlier.
- **USB.** `UsbConnector` finds the unit by VID/PID, asks the user for
  permission, claims the HID interface and exchanges 64-byte reports on the
  interrupt endpoints (SET_REPORT on the control endpoint if there is no OUT
  endpoint). The manifest offers to open the app when the unit is plugged in.
  Not tried on hardware yet.
- **Meters** are polled only while the Mixer or Channel screen is visible and
  the app is in the foreground.
- **Safety.** Loading a preset, storing one and sending the whole program ask
  for confirmation. Edits are sent at once, as in the GTK app.
- **Offline.** Without a connection, edits change the local program, which can
  be saved to a `.dsp206` file (same format as the GTK app) and sent later.
- Languages: English (default) and French (`values-fr`).
- Icon: an adaptive icon (background, foreground and themed monochrome
  layers, `res/drawable/ic_launcher_*.xml`) generated with the Linux icon and
  the Play Store icon `android/store/icon-512.png` by `tools/icon/make_icons.py`
  (`make icons`).

## 4. Publishing on Google Play (checklist)

1. Create an upload key once and keep it outside the repository:
   `keytool -genkeypair -v -keystore upload.jks -alias upload -keyalg RSA -keysize 4096 -validity 10000`.
   Done: the user's key is `~/keys/meredsp206-upload.jks` on the dev PC.
2. Create `android/keystore.properties` (ignored by git) with `storeFile`,
   `storePassword`, `keyAlias`, `keyPassword`. `storeFile` is relative to
   `android/` or absolute.
3. Raise `versionCode` (and `versionName`) in `app/build.gradle.kts` for every
   upload.
4. `cd android && ./gradlew :app:bundleRelease` →
   `app/build/outputs/bundle/release/app-release.aab`.
5. In Play Console: create the app, enable Play App Signing, upload the bundle
   to internal testing first, then fill in the listing (§4.1) and the app
   content answers (§4.2).
6. A personal developer account created after 2023-11-13 gets production
   access only after a closed test with at least 12 testers opted in for 14
   days in a row (Play Console help, checked 2026-12-01). Open testing does
   not count. Testers can use the demo mode.
7. The application ID `io.github.flogfr.meredsp206` cannot change after the
   first upload. The visible name can (§4.3).
8. Name and listing: say "for the t.racks DSP 206" but do not use the t.racks
   or Thomann names or logos as the app's name or icon, and state that the app
   is not affiliated with them.

### 4.1 Listing assets (`android/store/`)

| Play Console field | Source |
|---|---|
| App icon, 512 × 512 | `icon-512.png` (from `make icons`) |
| Feature graphic, 1024 × 500, no alpha | `feature-graphic.png` (from `make icons`; text kept off the centre, where Play draws the video's play button) |
| App name, short and full description | `listing/<locale>/title.txt`, `short_description.txt`, `full_description.txt` (fastlane file names), `en-US` and `fr-FR` |
| Privacy policy URL | `https://github.com/FlogFR/meredsp206/blob/main/PRIVACY.md` |
| Video | the user's YouTube demo (public or unlisted, ads off); the edited cut of 2026-12-01 (35.9 s, no sound) is `~/Videos/Mere DSP 206 Android - demo.mp4` on the dev PC |
| Phone screenshots | `phone-screenshots/*.png`, uploaded in file-name order: 7 of the user's Moto G86 captures (demo mode and their own program, 2026-11-17 and 2026-12-01) |

The phone captures are 1220 × 2712, longer than Play's limit of twice the short
side [guess: Play Console rule, not rechecked on 2026-12-05]. Each one has its
status and navigation bars cut and its sides padded to 9:16 (1388 × 2467), the
format Play wants for promotion:
`magick IN -crop 1220x2467+0+110 +repage -background '#14140C' -gravity center -extent 1388x2467 -fill '#202018' -draw 'rectangle 0,2242 83,2466' -draw 'rectangle 1304,2242 1387,2466' -alpha off -strip PNG24:OUT`
(the two rectangles extend the app's bottom bar into the padding).

`tools/tests/test_store.py` checks the Play length limits, the app name, the
non-affiliation notice, the screenshot format and that `PRIVACY.md` lists
every permission of the manifest. A new permission or any data leaving the phone means updating
`PRIVACY.md` and the data safety form first.

### 4.2 App content answers

- Privacy policy: the URL above. Ads: no. Advertising ID: not used.
- Data safety: no data collected, no data shared.
- App access: everything works without an account (demo mode without a unit).
- Target audience: 18 and over (keeps the app out of the Families rules).
- Content rating questionnaire: a utility with no user content.

### 4.3 Renaming to "Mere DSP" (2026-12-11)

The user renamed the app from "Mere DSP 206" to "Mere DSP" during the closed
test, because the app could later control other processors than the DSP 206.
Only the visible name changed: the Android `app_name`, the GTK window title and
About dialog (`APP_NAME` in `crates/dsp206-gtk/src/app.rs`), the desktop
entry, the Play title and descriptions, the feature graphic and `PRIVACY.md`.
Version 1.0.1, `versionCode` 2.

Unchanged on purpose: the application ID `io.github.flogfr.meredsp206` (item
7 above: a new ID would be a new app, without the testers, their 14 days or
the listing), the Kotlin packages, the Linux app ID `org.meredsp206.Editor`,
the binary and `.deb` package `meredsp206` (v1.0 installs upgrade in place),
the repository name, and everything specific to the DSP 206 protocol (`dsp206`
CLI, `dsp206-*` crates, `.dsp206` files, the "No DSP 206 ..." messages).
`tools/tests/test_store.py` (`AppNameTest`) checks both.

The 7 phone screenshots were not recaptured: the " 206" of their top-bar title
was painted over with the bar colour `#14140C` (box x 400–540, y 40–120; the
glyphs were at x 412–519, y 60–104, the subtitle starts at y 131). The renamed
app draws "Mere DSP" with the same font at the same place, so the result is
what 1.0.1 shows. The YouTube demo video still shows the old name.

Play Console steps (the user's, in order):

1. Build and upload the 1.0.1 bundle (`versionCode` 2) to the closed testing
   track. Testers get it as an update of the same app; the launcher label
   changes after the update.
2. Main store listing, for English and French: app name "Mere DSP", full
   description from `listing/<locale>/full_description.txt`, the new
   `feature-graphic.png` and the 7 screenshots. The listing change goes
   through review [guess: review delay not measured].
3. The closed test keeps running: the 14 days count opted-in testers, and
   neither a new release nor a listing edit opts them out [guess: from the
   Play Console help as read on 2026-12-01, not rechecked].

## 5. Open points

- Not yet run against the real unit over USB OTG.
- Through the ISP box the unit stops answering after 1–2 s (connection.md §4);
  through a Nighthawk M1 router it kept answering (§6). The app shows a silence
  ("not answering") and keeps sending; it cannot fix it.
- Lock/PTS, test tone, device ID/IP setup and HPF/LPF bypass are not in the UI
  (as in the GTK app).
