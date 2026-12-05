First release of **meredsp206**, a native editor for the t.racks DSP 206 loudspeaker processor (2 in / 6 out): a GTK 4 / libadwaita app and the `dsp206` command-line tool for Linux, and an Android app for Wi-Fi or USB OTG.

## Downloads

| File | For |
|---|---|
| `meredsp206_1.0.0_amd64.deb` | Debian 13, Ubuntu 25.04 or newer (x86-64) |
| `meredsp206-1.0.0-linux-x86_64.tar.gz` | other x86-64 distributions with GTK 4.14 and libadwaita 1.6 or newer |
| `meredsp206-1.0.0-android.apk` | Android 8.0 or newer |

## Install

**Debian / Ubuntu**, from the download folder:

```bash
sudo apt install ./meredsp206_1.0.0_amd64.deb
```

This installs *Mere DSP 206* (application menu, or `meredsp206`), the `dsp206` tool and the udev rule that gives your user access to the unit over USB. Replug the unit if it was already connected. Remove with `sudo apt remove meredsp206`.

**Other distributions:**

```bash
tar xzf meredsp206-1.0.0-linux-x86_64.tar.gz
cd meredsp206-1.0.0-linux-x86_64 && sudo ./install.sh
```

Files go to `/usr/local`; `sudo ./install.sh --uninstall` removes them.

**Android:** open this page on the phone, tap `meredsp206-1.0.0-android.apk`, open the download and allow installing apps from that source, then *Install*. If Play Protect warns about an unknown app: *More details → Install anyway*. The APK is signed with a development key, so a later APK built elsewhere may ask you to uninstall this one first.

Full instructions: [README → Install](https://github.com/FlogFr/meredsp206/blob/v1.0/README.md#install).

## Status

- **Real unit** (Linux app and `dsp206`), over USB and over a network cable plugged straight into the computer: reads the whole program and the meters, stores presets, and 15 kinds of edits were checked on two outputs.
- **Network through a router**: the unit stops answering 1 to 2 s after a client connects (its Ethernet module sends traffic of its own, see [connection behaviour](https://github.com/FlogFr/meredsp206/blob/v1.0/claude/docs/connection.md)): use USB or a direct cable.
- **Android**: tested against the simulated unit only, not yet on a phone or on the real unit.
- Demo mode without a unit: `meredsp206 --demo`, or *Device → Start the demo* on Android.

## How this was built and checked

- Linux: built on Ubuntu 25.04 (glibc 2.41, GTK 4.18, libadwaita 1.7). `make check` passes. The `.deb` was installed with `apt` in a clean Ubuntu 25.04 system and the app started in demo mode; the tarball's `install.sh` was run both ways.
- Android: debug build; 116 protocol tests, 3 UI tests on Robolectric and Android lint pass.

SHA-256:

```
e2e2746d0ed831f92b03ae547eb1fde96e3a0ad374cfa910077f2870086c835f  meredsp206_1.0.0_amd64.deb
4fcd1faf14b8078d739918e2f69489331c4c5c943e3cbffc77a70852b14691d5  meredsp206-1.0.0-linux-x86_64.tar.gz
ba5524b0ac630b6f65186d112a173fd0ebe2d5cca2e5b959be34f1cc63bea0e4  meredsp206-1.0.0-android.apk
```

This project is not affiliated with Thomann or the manufacturer of the DSP 206.
