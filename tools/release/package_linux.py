#!/usr/bin/env python3
"""Build the Linux release packages from target/release (claude/docs/release.md).

Writes into dist/:

  meredsp206_<version>_<arch>.deb            Debian 13, Ubuntu 25.04 or newer
  meredsp206-<version>-linux-<machine>.tar.gz   other distributions (install.sh)

Both hold the GUI (meredsp206), the command-line tool (dsp206), the desktop
entry, the icon and the udev rule for USB access. Build the binaries first
(cargo build --release) on a system whose libadwaita is at least 1.6, see
release.md. Needs dpkg-deb and dpkg-shlibdeps (package dpkg-dev).

Standard library only. Usage:
  python3 -I tools/release/package_linux.py [--release-dir DIR] [--out DIR]
"""
import argparse
import math
import pathlib
import platform
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import tomllib

ROOT = pathlib.Path(__file__).resolve().parents[2]
PACKAGE = "meredsp206"
APP_ID = "org.meredsp206.Editor"
BINARIES = ("meredsp206", "dsp206")
UDEV_RULE = "70-meredsp206.rules"
HOMEPAGE = "https://github.com/FlogFr/meredsp206"
# platform.machine() -> Debian architecture
DEB_ARCH = {"x86_64": "amd64", "aarch64": "arm64"}

DESCRIPTION = """\
editor for the t.racks DSP 206 loudspeaker processor
Controls a t.racks DSP 206 (2 inputs, 6 outputs) over USB or the network:
mixer with level meters, gain, delay, EQ, crossover, gate, compressor,
limiter, routing and presets. Includes the GTK app (meredsp206), the dsp206
command-line tool and a udev rule that lets the logged-in user open the unit
over USB. Not affiliated with Thomann or the manufacturer of the DSP 206."""

# Applies the USB rule to a unit that is already plugged in. Harmless without
# a running udev (containers, chroots).
UDEV_RELOAD = """\
#!/bin/sh
set -e
if command -v udevadm >/dev/null 2>&1; then
    udevadm control --reload-rules || true
    udevadm trigger --subsystem-match=hidraw --action=change || true
fi
exit 0
"""


def version():
    """The workspace version, shared by every crate (Cargo.toml)."""
    with open(ROOT / "Cargo.toml", "rb") as f:
        return tomllib.load(f)["workspace"]["package"]["version"]


def payload(release_dir):
    """Installed files relative to the prefix: path -> (source, mode)."""
    release_dir = pathlib.Path(release_dir)
    files = {f"bin/{name}": (release_dir / name, 0o755) for name in BINARIES}
    files[f"share/applications/{APP_ID}.desktop"] = (ROOT / f"data/{APP_ID}.desktop", 0o644)
    icon = f"share/icons/hicolor/scalable/apps/{APP_ID}.svg"
    files[icon] = (ROOT / "data/icons/hicolor/scalable/apps" / f"{APP_ID}.svg", 0o644)
    return files


def check_binaries(release_dir):
    missing = [name for name in BINARIES if not (pathlib.Path(release_dir) / name).is_file()]
    if missing:
        raise SystemExit(f"missing {', '.join(missing)} in {release_dir}: run cargo build --release first")


def control(ver, arch, depends, installed_kib):
    """The DEBIAN/control file."""
    summary, *body = DESCRIPTION.splitlines()
    lines = [
        f"Package: {PACKAGE}",
        f"Version: {ver}",
        f"Architecture: {arch}",
        f"Maintainer: {PACKAGE} <{HOMEPAGE}/issues>",
        f"Installed-Size: {installed_kib}",
        f"Depends: {depends}",
        "Section: sound",
        "Priority: optional",
        f"Homepage: {HOMEPAGE}",
        f"Description: {summary}",
    ]
    lines += [f" {line}" if line else " ." for line in body]
    return "\n".join(lines) + "\n"


def _put(src, dest, mode):
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, dest)
    dest.chmod(mode)


def _fix_dir_modes(root):
    root.chmod(0o755)
    for path in root.rglob("*"):
        if path.is_dir():
            path.chmod(0o755)


def stage_deb(release_dir, root):
    """Lay out the package's files under root (the future /)."""
    for rel, (src, mode) in payload(release_dir).items():
        _put(src, root / "usr" / rel, mode)
    _put(ROOT / "data/udev" / UDEV_RULE, root / "usr/lib/udev/rules.d" / UDEV_RULE, 0o644)
    _fix_dir_modes(root)


def shlib_depends(stage_parent, binaries):
    """Run dpkg-shlibdeps on the staged binaries; it needs a debian/control."""
    (stage_parent / "debian").mkdir(exist_ok=True)
    (stage_parent / "debian/control").write_text(
        f"Source: {PACKAGE}\n\nPackage: {PACKAGE}\nArchitecture: any\n"
    )
    out = subprocess.run(
        ["dpkg-shlibdeps", "-O", *[str(b) for b in binaries]],
        cwd=stage_parent, check=True, capture_output=True, text=True,
    ).stdout
    for line in out.splitlines():
        if line.startswith("shlibs:Depends="):
            return line.split("=", 1)[1]
    raise SystemExit("dpkg-shlibdeps found no dependencies")


def build_deb(release_dir, out_dir, ver, arch, depends=None):
    """Write the .deb; depends defaults to what dpkg-shlibdeps finds."""
    out_dir = pathlib.Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        parent = pathlib.Path(tmp)
        root = parent / "debian" / PACKAGE
        stage_deb(release_dir, root)
        if depends is None:
            depends = shlib_depends(parent, [root / "usr/bin" / name for name in BINARIES])
        size = sum(p.stat().st_size for p in root.rglob("*") if p.is_file())
        meta = root / "DEBIAN"
        meta.mkdir(mode=0o755)
        (meta / "control").write_text(control(ver, arch, depends, math.ceil(size / 1024)))
        for script in ("postinst", "postrm"):
            (meta / script).write_text(UDEV_RELOAD)
            (meta / script).chmod(0o755)
        _fix_dir_modes(root)
        deb = out_dir / f"{PACKAGE}_{ver}_{arch}.deb"
        subprocess.run(
            ["dpkg-deb", "--root-owner-group", "-Zxz", "--build", str(root), str(deb)],
            check=True, capture_output=True,
        )
    return deb


def tarball_members(release_dir):
    """Files of the tarball, relative to its top folder: path -> (source, mode)."""
    files = payload(release_dir)
    files[f"udev/{UDEV_RULE}"] = (ROOT / "data/udev" / UDEV_RULE, 0o644)
    files["install.sh"] = (ROOT / "tools/release/install.sh", 0o755)
    return files


def build_tarball(release_dir, out_dir, ver, machine):
    out_dir = pathlib.Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    top = f"{PACKAGE}-{ver}-linux-{machine}"
    path = out_dir / f"{top}.tar.gz"

    def owned_by_root(info):
        info.uid = info.gid = 0
        info.uname = info.gname = "root"
        return info

    members = tarball_members(release_dir)
    with tarfile.open(path, "w:gz") as tar:
        dirs = {top}
        for rel in members:
            parts = pathlib.PurePosixPath(rel).parts[:-1]
            dirs.update(f"{top}/{'/'.join(parts[:i])}" for i in range(1, len(parts) + 1))
        for name in sorted(dirs):
            info = owned_by_root(tarfile.TarInfo(name))
            info.type, info.mode, info.mtime = tarfile.DIRTYPE, 0o755, int(time.time())
            tar.addfile(info)
        for rel, (src, mode) in sorted(members.items()):
            info = owned_by_root(tar.gettarinfo(str(src), f"{top}/{rel}"))
            info.mode = mode
            with open(src, "rb") as f:
                tar.addfile(info, f)
    return path


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--release-dir", default=ROOT / "target/release", type=pathlib.Path)
    parser.add_argument("--out", default=ROOT / "dist", type=pathlib.Path)
    args = parser.parse_args(argv)

    machine = platform.machine()
    if machine not in DEB_ARCH:
        raise SystemExit(f"unsupported machine {machine}")
    check_binaries(args.release_dir)
    ver = version()
    for path in (
        build_deb(args.release_dir, args.out, ver, DEB_ARCH[machine]),
        build_tarball(args.release_dir, args.out, ver, machine),
    ):
        print(path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
