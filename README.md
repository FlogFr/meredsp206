# Mere DSP

**Mere DSP** (`meredsp206`) is a native Linux editor for digital loudspeaker
processors. It currently supports the **t.racks DSP 206** (2 in / 6 out),
controlled over USB or the local network. It aims to cover every feature
of the Windows-only *the t.racks DSP 206 Processor Editor V1.05*, with a
cleaner, faster interface. An **Android app** controls the same unit from a
phone, over Wi-Fi or USB OTG (see [Android app](#android-app)).

> **Project status: early.** The device protocol has been reverse engineered and
> documented ([claude/docs/protocol.md](claude/docs/protocol.md)). The protocol
> library, the link (USB and network), the `dsp206` command-line tool and the
> `meredsp206` GUI are written and tested against a simulated unit, but not yet
> fully checked on real hardware. The sections below marked *(planned)*
> describe the target.

## Features (planned)

- Connect over USB, find DSP 206 units on the LAN automatically, or connect by IP.
- Mixer view: all 8 channels at a glance with level meters, gain, mute, polarity
  and names.
- Per input: gain, mute, polarity, delay, noise gate, 31-band graphic EQ,
  8-band parametric EQ, high-pass and low-pass filters.
- Per output: input routing matrix with mix levels, gain, mute, polarity, delay,
  9-band parametric EQ, high-pass/low-pass (Butterworth, Bessel, Linkwitz-Riley up
  to 48 dB/oct), RMS compressor and peak limiter.
- Channel linking and copying, channel names.
- Presets on the device: list, recall, store with a name. Save and load programs
  as files.
- Test tone generator (pink noise, white noise, sine), device lock.
- Offline mode to prepare a program without the device.

The target look is in [`design/`](design/):

![Mixer view](design/mixer-view.png)

## Requirements

- Linux on x86-64: Debian 13 (trixie) or newer, Ubuntu 25.04 or newer, or
  another distribution with GTK 4.14 and libadwaita 1.6 or newer.
- Or an Android phone with Android 8.0 or newer (see [Android app](#android-app)).
- A t.racks DSP 206, plugged into a USB port or reachable on your network
  (factory IP `192.168.1.101`, TCP port `9761`).

## Install

Ready-made packages are attached to each
[GitHub release](https://github.com/FlogFr/meredsp206/releases). Download the
file for your system from the release's *Assets* list (version 1.0.0 shown
here).

| System | File |
|---|---|
| Debian 13, Ubuntu 25.04 or newer | `meredsp206_1.0.0_amd64.deb` |
| Other Linux distributions (x86-64) | `meredsp206-1.0.0-linux-x86_64.tar.gz` |
| Android 8.0 or newer | `meredsp206-1.0.0-android.apk` |

### Linux: Debian and Ubuntu

From the folder where the file was downloaded:

```bash
sudo apt install ./meredsp206_1.0.0_amd64.deb
```

The `./` matters: it tells `apt` to install the local file, and it pulls in
GTK 4 and libadwaita if they are missing. This installs the app *Mere DSP*
(command `meredsp206`), the command-line tool `dsp206`, the desktop entry, the
icon and the udev rule that gives your user access to the unit over USB.
Unplug and replug the unit once if it was already connected.

To update, install the newer `.deb` the same way. To remove:
`sudo apt remove meredsp206`.

### Linux: other distributions

The tarball holds the same files and an install script. It needs GTK 4.14 and
libadwaita 1.6 or newer from your distribution (package names such as `gtk4`
and `libadwaita`).

```bash
tar xzf meredsp206-1.0.0-linux-x86_64.tar.gz
```

```bash
cd meredsp206-1.0.0-linux-x86_64 && sudo ./install.sh
```

Files go to `/usr/local` (set `PREFIX` to change it) and the udev rule to
`/etc/udev/rules.d`. To remove: `sudo ./install.sh --uninstall` from the same
folder.

### Android

1. On the phone, open the
   [releases page](https://github.com/FlogFr/meredsp206/releases) in the
   browser and tap `meredsp206-1.0.0-android.apk` under *Assets*.
2. Open the downloaded file (from the download notification or the *Files*
   app). The first time, Android asks to allow installing apps from this
   source: tap *Settings*, allow it, go back and tap *Install*.
3. Google Play Protect may warn that it does not know the app: choose *More
   details → Install anyway*.

The app is not on Google Play yet. Its APK is signed with a development key:
if Android refuses a newer APK with *App not installed* or *conflicts with an
existing package*, uninstall the old version first.

From a computer with the Android platform tools and USB debugging on the
phone, `adb install -r meredsp206-1.0.0-android.apk` does the same.

Then see [Android app](#android-app) to connect to the unit.

## USB access

Over USB the unit appears as a HID device named *Musicrown Dsp Process*
(`0168:0821`), for example `/dev/hidraw5`. Linux gives that node to root
only. The `.deb` package and `install.sh` install a udev rule that lets the
logged-in user open it. When you build from source, install the rule once
yourself:

```bash
sudo install -m 644 data/udev/70-meredsp206.rules /etc/udev/rules.d/
sudo udevadm control --reload && sudo udevadm trigger --subsystem-match=hidraw
```

`dsp206 discover` lists the units it finds on USB and on the network.

USB and a [direct network cable](#direct-network-cable) are the reliable
links: on our unit every request is answered within about 20 ms. Through a
router, the network link loses replies after a second or two (see
[connection behaviour](claude/docs/connection.md)). The cause is on the unit's
side: about a second after a client connects, its Ethernet module starts
sending traffic of its own through the router, and the DSP stops answering
until up to about 45 s after the client leaves. The original Windows editor sends
exactly the same frames. `python3 -I tools/probe/module_watch.py` (needs
`dumpcap`) measures that traffic.

## Direct network cable

Plugged straight into the computer's Ethernet port, the unit has no router to
talk to and answers every request. It keeps its fixed address (factory
`192.168.1.101`) and nobody answers DHCP on the cable, so give the port a fixed
address in the unit's subnet. With NetworkManager, replace `enp42s0` with your
port (`ip -br link`):

```bash
nmcli con add type ethernet ifname enp42s0 con-name "DSP 206 direct" ipv4.method manual ipv4.addresses 192.168.1.86/32 ipv4.routes 192.168.1.101/32 ipv4.never-default yes ipv6.method disabled connection.autoconnect-priority 10
```

```bash
nmcli con up "DSP 206 direct"
```

The `/32` address and the single route send only the unit's traffic through
the cable, so a Wi-Fi network in the same `192.168.1.x` range keeps working.
*Scan network* then finds the unit: it sends its probe from every address of
the computer. When nobody answers and a port has a cable but no address, the
scan says so. To undo: `nmcli con delete "DSP 206 direct"`.

## Build from source

The [packages](#install) are built this way. Install the build dependencies:

```bash
sudo apt install build-essential pkg-config libgtk-4-dev libadwaita-1-dev cargo rustc
```

Build:

```bash
cargo build --release
```

The binaries are written to `target/release/`: `meredsp206` (GUI) and `dsp206`
(command-line tool).

### Install from source

Build as your normal user, then install as root:

```bash
cargo build --release
sudo make install PREFIX=/usr/local
```

This installs both binaries (`meredsp206`, `dsp206`), the desktop entry
*Mere DSP* and its icon, so the app appears in the GNOME application grid.
Remove them with `sudo make uninstall PREFIX=/usr/local`. Packagers can set
`DESTDIR`. `make dist-linux` and `make dist-android` build the release packages
(see [claude/docs/release.md](claude/docs/release.md)).

## Usage

1. Plug the DSP 206 into a USB port (see *USB access*), straight into the
   computer's Ethernet port (see *Direct network cable*), or into the same
   network as your computer.
2. Start *Mere DSP* from the application menu, or `meredsp206` in a
   terminal (add `--usb` to connect over USB at once, `--connect IP` for the
   network, or `--demo` for a simulated unit). From a source checkout, run
   `cargo run -p dsp206-gtk --` with the same options. On the *Device* page,
   use *Connect* on the USB row, or enter the IP address and use *Connect*
   below it.
3. The current program is read from the device. Every change you make is sent
   immediately.

The command-line tool does the same from a terminal (`cargo run -p dsp206-cli --`
instead of `dsp206` from a source checkout):

```bash
dsp206 --usb info          # identity, presets, current program
dsp206 --usb meters 10     # ten level-meter readings
dsp206 --host 192.168.1.101 info
```

`--hidraw /dev/hidrawN` picks a USB node when several are plugged in. Run
`dsp206 help` for every command.

Good to know: the DSP accepts only one network connection at a time. Close the
Windows editor or any other client first. After a network disconnection, wait
about one minute before reconnecting.

## Android app

The app in [`android/`](android/) controls the unit from an Android phone
(Android 8.0 or newer): over Wi-Fi when the unit's Ethernet port is on the same
network as the phone, or over USB with a USB-C OTG adapter. It has a mixer view
with meters, a channel editor (gain, delay, parametric and graphic EQ,
crossover, gate, compressor, limiter, routing, links), presets, program files,
a protocol log and a demo mode with a simulated unit. English and French.

> **Status: first version.** Tested against the simulated unit only; not yet
> on a phone or on the real unit. Through a router, our unit stops answering a
> second or two after connecting ([connection behaviour](claude/docs/connection.md));
> try USB OTG if that happens.

### Try it on a phone

Install the APK from the latest release (see [Install → Android](#android)).
To run your own build instead:

1. On the phone: *Settings → About phone*, tap *Build number* seven times, then
   enable *Developer options → USB debugging*.
2. Install [Android Studio](https://developer.android.com/studio), open the
   `android/` folder, plug the phone in over USB, accept the debugging prompt
   on the phone and press *Run*.

Or from a terminal, with the Android SDK installed (`ANDROID_HOME` set):

```bash
cd android && ./gradlew installDebug
```

Every push that touches `android/` also builds `app-debug.apk` on GitHub
(*Android* workflow run, *Artifacts*), which installs the same way as the
release APK.

In the app: *Device* page → *Start the demo* to look around without a unit, or
*Search the network* / type the unit's address (factory `192.168.1.101`) and
*Connect*. The phone and the unit must be on the same subnet.

### Build and check

```bash
make android-core     # protocol tests on the JVM (JDK 17+ only)
make android-check    # + UI tests on Robolectric and Android lint (needs the SDK)
make android-apk      # android/app/build/outputs/apk/debug/app-debug.apk
```

Publishing on Google Play (signing, App Bundle, listing) is described in
[claude/docs/android.md](claude/docs/android.md#4-publishing-on-google-play-checklist).

## Development

Requirements: Rust 1.84 or newer (`cargo`, `rustfmt`, `clippy`), Python 3, `make`.

```bash
make check
```

This runs the formatter check, clippy with warnings as errors, the Rust tests
(including replays of frames captured on a real DSP 206) and the Python tests
for the tools and the documentation. Other targets: `make test`, `make lint`,
`make fmt`, `make design`.

## Documentation

- [Product overview and feature inventory](claude/docs/overview.md)
- [Protocol (USB and network)](claude/docs/protocol.md)
- [Program memory map and value encodings](claude/docs/memory-map.md)
- [Connection behaviour](claude/docs/connection.md)
- [Planned architecture](claude/docs/architecture.md)
- [Android app](claude/docs/android.md)
- [Release packages](claude/docs/release.md)

## Legal

This project is not affiliated with Thomann or the manufacturer of the DSP 206.
The protocol was studied for interoperability. No vendor code or assets are
included in this repository.
