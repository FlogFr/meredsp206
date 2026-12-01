"""Release packages (tools/release/, claude/docs/release.md)."""
import importlib.util
import os
import pathlib
import re
import shutil
import stat
import subprocess
import tarfile
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]


def load_packager():
    spec = importlib.util.spec_from_file_location("package_linux", ROOT / "tools/release/package_linux.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


PKG = load_packager()
VERSION = PKG.version()
INSTALLED = {
    "bin/meredsp206": 0o755,
    "bin/dsp206": 0o755,
    "share/applications/org.meredsp206.Editor.desktop": 0o644,
    "share/icons/hicolor/scalable/apps/org.meredsp206.Editor.svg": 0o644,
}


class FakeRelease:
    """A target/release with stand-in binaries, so tests need no cargo build."""

    def __enter__(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = pathlib.Path(self.tmp.name, "release")
        self.dir.mkdir()
        for name in PKG.BINARIES:
            (self.dir / name).write_text(f"#!/bin/sh\necho {name}\n")
        self.out = pathlib.Path(self.tmp.name, "dist")
        return self

    def __exit__(self, *exc):
        self.tmp.cleanup()


class VersionTest(unittest.TestCase):
    def test_linux_and_android_versions_agree(self):
        gradle = (ROOT / "android/app/build.gradle.kts").read_text()
        self.assertEqual(re.search(r'versionName = "([^"]+)"', gradle).group(1), VERSION)

    def test_version_is_semantic(self):
        self.assertRegex(VERSION, r"^\d+\.\d+\.\d+$")


class PayloadTest(unittest.TestCase):
    def test_installed_files_and_modes(self):
        files = PKG.payload("target/release")
        self.assertEqual({rel: mode for rel, (_, mode) in files.items()}, INSTALLED)

    def test_data_sources_exist(self):
        for rel, (src, _) in PKG.payload("target/release").items():
            if not rel.startswith("bin/"):
                self.assertTrue(src.is_file(), src)
        self.assertTrue((ROOT / "data/udev" / PKG.UDEV_RULE).is_file())

    def test_desktop_entry_starts_the_packaged_binary(self):
        desktop = (ROOT / f"data/{PKG.APP_ID}.desktop").read_text()
        self.assertIn("\nExec=meredsp206\n", desktop)
        self.assertIn(f"\nIcon={PKG.APP_ID}\n", desktop)

    def test_missing_binaries_are_reported(self):
        with tempfile.TemporaryDirectory() as tmp, self.assertRaises(SystemExit) as err:
            PKG.check_binaries(tmp)
        self.assertIn("cargo build --release", str(err.exception))


class ControlTest(unittest.TestCase):
    def test_fields(self):
        text = PKG.control("1.2.3", "amd64", "libgtk-4-1 (>= 4.14)", 1500)
        fields = dict(line.split(": ", 1) for line in text.splitlines() if not line.startswith(" "))
        self.assertEqual(fields["Package"], "meredsp206")
        self.assertEqual(fields["Version"], "1.2.3")
        self.assertEqual(fields["Architecture"], "amd64")
        self.assertEqual(fields["Depends"], "libgtk-4-1 (>= 4.14)")
        self.assertEqual(fields["Installed-Size"], "1500")
        self.assertTrue(text.endswith("\n"))

    def test_description_continuation_lines(self):
        text = PKG.control("1.0.0", "amd64", "libc6", 1)
        body = text.split("Description: ", 1)[1].splitlines()[1:]
        self.assertTrue(body)
        for line in body:
            self.assertTrue(line.startswith(" ") and len(line) <= 80, repr(line))


class TarballTest(unittest.TestCase):
    def test_layout_and_install_script(self):
        with FakeRelease() as rel:
            path = PKG.build_tarball(rel.dir, rel.out, VERSION, "x86_64")
            top = f"meredsp206-{VERSION}-linux-x86_64"
            self.assertEqual(path.name, f"{top}.tar.gz")
            with tarfile.open(path) as tar:
                files = {m.name: m for m in tar.getmembers() if m.isfile()}
                self.assertTrue(all(m.uid == 0 and m.gid == 0 for m in tar.getmembers()))
                expected = dict(INSTALLED, **{"udev/70-meredsp206.rules": 0o644, "install.sh": 0o755})
                self.assertEqual({n[len(top) + 1:]: m.mode for n, m in files.items()}, expected)
                tar.extractall(rel.out, filter="data")

            dest = pathlib.Path(rel.tmp.name, "root")
            env = dict(os.environ, DESTDIR=str(dest), PREFIX="/usr/local", UDEV_DIR="/etc/udev/rules.d")
            script = rel.out / top / "install.sh"
            subprocess.run(["sh", str(script)], env=env, check=True, capture_output=True)
            for name, mode in INSTALLED.items():
                installed = dest / "usr/local" / name
                self.assertEqual(installed.stat().st_mode & 0o777, mode, name)
            rule = dest / "etc/udev/rules.d/70-meredsp206.rules"
            self.assertEqual(rule.read_bytes(), (ROOT / "data/udev/70-meredsp206.rules").read_bytes())

            subprocess.run(["sh", str(script), "--uninstall"], env=env, check=True, capture_output=True)
            self.assertEqual([p for p in dest.rglob("*") if p.is_file()], [])

    def test_install_script_rejects_unknown_options(self):
        result = subprocess.run(["sh", str(ROOT / "tools/release/install.sh"), "--bogus"], capture_output=True)
        self.assertEqual(result.returncode, 2)


@unittest.skipUnless(shutil.which("dpkg-deb"), "dpkg-deb not installed")
class DebTest(unittest.TestCase):
    def test_contents_and_control(self):
        with FakeRelease() as rel:
            deb = PKG.build_deb(rel.dir, rel.out, VERSION, "amd64", depends="libadwaita-1-0 (>= 1.6)")
            self.assertEqual(deb.name, f"meredsp206_{VERSION}_amd64.deb")
            field = lambda name: subprocess.run(
                ["dpkg-deb", "-f", str(deb), name], check=True, capture_output=True, text=True
            ).stdout.strip()
            self.assertEqual(field("Version"), VERSION)
            self.assertEqual(field("Depends"), "libadwaita-1-0 (>= 1.6)")
            listing = subprocess.run(["dpkg-deb", "-c", str(deb)], check=True, capture_output=True, text=True).stdout
            entries = {line.split()[-1]: line.split()[:2] for line in listing.splitlines()}
            expected = {f"./usr/{rel}": mode for rel, mode in INSTALLED.items()}
            expected["./usr/lib/udev/rules.d/70-meredsp206.rules"] = 0o644
            for path, mode in expected.items():
                perms, owner = entries[path]
                self.assertEqual(owner, "root/root", path)
                self.assertEqual(perms, stat.filemode(stat.S_IFREG | mode), path)
            control = subprocess.run(["dpkg-deb", "-I", str(deb)], check=True, capture_output=True, text=True).stdout
            self.assertIn("postinst", control)


if __name__ == "__main__":
    unittest.main()
