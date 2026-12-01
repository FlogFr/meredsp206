# Releases

How the packages attached to a GitHub release are built and published. The
user-facing install steps are in `README.md` (*Install*).

Releases so far:

| Tag | Date | Assets | Published |
|---|---|---|---|
| `v1.0` | 2026-12-01 | `.deb`, Linux tarball, Android APK | by the user on 2026-12-01, tag on `24f52bb`, from files built in a cloud session (§4) |

## 1. Assets

| File | Built by | For |
|---|---|---|
| `meredsp206_<version>_amd64.deb` | `make dist-linux` | Debian 13, Ubuntu 25.04 or newer |
| `meredsp206-<version>-linux-x86_64.tar.gz` | `make dist-linux` | other x86-64 distributions, `install.sh` inside |
| `meredsp206-<version>-android.apk` | `make dist-android` | Android 8.0 or newer (sideloaded) |

`<version>` is the workspace version in `Cargo.toml`. The Android
`versionName` in `android/app/build.gradle.kts` must be the same
(`tools/tests/test_release.py` checks it). The tag is `v` plus the version
without a trailing `.0` patch (`v1.0` for 1.0.0), as the user asked for the
first release.

Both Linux packages hold `meredsp206`, `dsp206`, the desktop entry, the icon
and the udev rule (`data/udev/70-meredsp206.rules`): the `.deb` puts the rule
in `/usr/lib/udev/rules.d/` and reloads udev from `postinst`/`postrm`;
`install.sh` copies it to `/etc/udev/rules.d/`. Debian's own dpkg triggers
refresh the icon cache and the desktop database for the `.deb`.

## 2. Linux build environment

The GTK app needs libadwaita 1.6 or newer at build time (`v1_6` feature of the
`libadwaita` crate), which Ubuntu 24.04 (1.5) does not have. Build on Debian 13
or Ubuntu 25.04: same glibc (2.41), GTK 4.18 and libadwaita 1.7. The binaries
of v1.0 need only `GLIBC_2.35` symbols, and `dpkg-shlibdeps` derives the
`.deb` dependencies from them (`libadwaita-1-0 (>= 1.6~beta)`,
`libgtk-4-1 (>= 4.12.0)`, `libc6 (>= 2.35)`, ...).

In a cloud session (Ubuntu 24.04 host), v1.0 was built in an `ubuntu:25.04`
Docker container, because the proxy refuses `deb.debian.org`:

```bash
dockerd > /tmp/dockerd.log 2>&1 &          # no daemon runs by default
docker run -d --name mere-build --network host \
  -v /root/.ccr/ca-bundle.crt:/etc/ssl/ccr-ca.crt:ro \
  -v /root/.cargo:/root/.cargo -v /root/.rustup:/root/.rustup \
  -v "$PWD":/src -e CARGO_TARGET_DIR=/target -e CARGO_NET_OFFLINE=true \
  -e PATH=/root/.cargo/bin:/usr/sbin:/usr/bin:/sbin:/bin ubuntu:25.04 sleep infinity
```

Inside it, apt must use HTTPS through the proxy (plain HTTP gets 405): rewrite
`http://` to `https://` in `/etc/apt/sources.list.d/ubuntu.sources`, set
`Acquire::https::CAInfo` and `Acquire::https::Proxy` in
`/etc/apt/apt.conf.d/`, then install `build-essential pkg-config
libgtk-4-dev libadwaita-1-dev dpkg-dev python3 make git`. Run `cargo fetch` on
the host first, then in the container:

```bash
make check
cargo build --release --locked
make dist-linux RELEASE_DIR=/target/release
```

v1.0 was checked by installing the `.deb` with `apt` in a clean `ubuntu:25.04`
container and running `meredsp206 --demo` under `xvfb-run`, and by running
`install.sh` and `install.sh --uninstall` from the tarball.

## 3. Android build

`make android-check`, then `make dist-android` (debug APK, see
[android.md](android.md) §2 for the SDK). In a cloud session Maven Central
answered HTTP 429; a Gradle init script in `~/.gradle/init.d/` (outside the
repository) pointed `repo.maven.apache.org` at `gcp.mirrors.maven.org`.

The release APK is the **debug** build: it is what the Robolectric tests run,
and a release build needs the upload key (android.md §4), which the cloud
sessions do not have. The debug key is generated per machine, so an APK built
elsewhere cannot update one built here: Android asks to uninstall first. A
fixed signing key (the Play upload key, or a project debug keystore) would
remove that; the user has not chosen one yet.

## 4. Publishing

Cloud sessions may not create releases: `POST repos/FlogFr/meredsp206/releases`
answers HTTP 403, *Creating, editing, or deleting releases is not permitted
for this session type*. Do not work around it. The session sends the three
files and the release notes to the user, who publishes them from their
computer, either with the GitHub CLI:

```bash
gh release create v1.0 --repo FlogFr/meredsp206 --target <commit> --title "meredsp206 1.0" \
  --notes-file release-notes-v1.0.md meredsp206_1.0.0_amd64.deb \
  meredsp206-1.0.0-linux-x86_64.tar.gz meredsp206-1.0.0-android.apk
```

or on github.com: *Releases → Draft a new release*, new tag `v1.0` on the
release commit, paste the notes, drop the three files on *Attach binaries*.

The release notes repeat the install steps of `README.md`, list what was
tested (simulated unit, real unit over USB and the direct cable, never on a
phone yet) and give the SHA-256 of each file.
