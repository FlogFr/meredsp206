# Privacy policy

This policy covers the **Mere DSP 206** Android app
(`io.github.flogfr.meredsp206`), published on Google Play by FlogFR, and the
`meredsp206` and `dsp206` Linux programs from the same project.

Last updated: 2026-12-01.

## Summary

The app collects no personal data. It has no account, no ads, no analytics and
no crash reporting. It sends nothing to the developer or to anyone else.

## Network use

The app talks only to your DSP 206 loudspeaker processor:

- over the local network, at the address of the unit (TCP port 9761), and with
  a discovery broadcast on UDP port 30303 to find units on that network;
- or over USB.

It connects to no other server.

## Data stored on your device

- The IP address and device ID of the unit you last used, so the app can
  connect again. They stay in the app's private storage, are excluded from
  backups and are deleted when you uninstall the app.
- Program files (`.dsp206`) that you choose to save, at the place you pick. The
  app opens a file only when you select it.

## Permissions

- **Internet** and **network state**: to reach the unit on the local network
  over Wi-Fi.
- **USB**: Android asks you before the app may use a unit plugged in over USB.

## Children

The app is not directed at children.

## Changes

Changes to this policy are published in this file. Its history is in the
project repository: <https://github.com/FlogFR/meredsp206>.

## Contact

Questions about this policy: open an issue at
<https://github.com/FlogFR/meredsp206/issues>.
