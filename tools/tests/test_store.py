"""Google Play listing texts (android/store/listing/) and the privacy policy (PRIVACY.md)."""
import pathlib
import re
import struct
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
LISTING = ROOT / "android/store/listing"
SCREENSHOTS = ROOT / "android/store/phone-screenshots"
LOCALES = ("en-US", "fr-FR")
# Play Console limits, in characters.
LIMITS = {"title.txt": 30, "short_description.txt": 80, "full_description.txt": 4000}
VENDORS = ("t.racks", "thomann", "musicrown")


def listing(locale, name):
    return (LISTING / locale / name).read_text(encoding="utf-8").strip()


class ListingTest(unittest.TestCase):
    def test_every_locale_has_every_text_within_the_play_limits(self):
        for locale in LOCALES:
            for name, limit in LIMITS.items():
                text = listing(locale, name)
                self.assertTrue(text, f"{locale}/{name}")
                self.assertLessEqual(len(text), limit, f"{locale}/{name}")

    def test_title_is_the_app_name_without_vendor_names(self):
        strings = (ROOT / "android/app/src/main/res/values/strings.xml").read_text()
        app_name = re.search(r'<string name="app_name"[^>]*>([^<]+)<', strings).group(1)
        for locale in LOCALES:
            title = listing(locale, "title.txt")
            self.assertEqual(title, app_name)
            for vendor in VENDORS:
                self.assertNotIn(vendor, title.lower())

    def test_full_description_states_that_the_app_is_not_affiliated(self):
        self.assertIn("not affiliated", listing("en-US", "full_description.txt"))
        self.assertIn("ni affilié", listing("fr-FR", "full_description.txt"))

    def test_translations_keep_the_same_structure(self):
        en = listing("en-US", "full_description.txt").splitlines()
        fr = listing("fr-FR", "full_description.txt").splitlines()
        self.assertEqual(len(en), len(fr))
        for a, b in zip(en, fr):
            self.assertEqual(a.startswith("•"), b.startswith("•"))
            self.assertEqual(a == "", b == "")


class PhoneScreenshotsTest(unittest.TestCase):
    def test_screenshots_meet_the_play_rules(self):
        shots = sorted(SCREENSHOTS.glob("*.png"))
        # Play takes 2 to 8; 4 or more in 9:16 with sides of 1080 px or more
        # also make the app eligible for promotion.
        self.assertTrue(4 <= len(shots) <= 8, len(shots))
        for shot in shots:
            data = shot.read_bytes()
            self.assertEqual(data[:8], b"\x89PNG\r\n\x1a\n", shot.name)
            width, height, depth, color = struct.unpack(">IIBB", data[16:26])
            # 24-bit PNG without alpha (colour type 2), long side at most
            # 3840 px and at most twice the short side.
            self.assertEqual((depth, color), (8, 2), shot.name)
            self.assertTrue(1080 <= width <= height <= 3840, shot.name)
            self.assertAlmostEqual(height / width, 16 / 9, delta=0.01, msg=shot.name)
            self.assertLess(len(data), 8 * 1024 * 1024, shot.name)


class PrivacyPolicyTest(unittest.TestCase):
    def setUp(self):
        # Whitespace-normalised, so line wrapping does not matter.
        self.policy = " ".join((ROOT / "PRIVACY.md").read_text().split())
        self.manifest = (ROOT / "android/app/src/main/AndroidManifest.xml").read_text()

    def test_names_the_application_id(self):
        gradle = (ROOT / "android/app/build.gradle.kts").read_text()
        app_id = re.search(r'applicationId = "([^"]+)"', gradle).group(1)
        self.assertIn(f"`{app_id}`", self.policy)

    def test_lists_every_permission_of_the_manifest(self):
        # A new permission must be explained in the policy (and in the Play
        # Console data safety form) before it ships.
        permissions = set(re.findall(r'<uses-permission android:name="android\.permission\.(\w+)"', self.manifest))
        self.assertEqual(permissions, {"INTERNET", "ACCESS_NETWORK_STATE"})
        self.assertIn("**Internet**", self.policy)
        self.assertIn("**network state**", self.policy)

    def test_backup_claim_matches_the_manifest(self):
        self.assertIn("excluded from backups", self.policy)
        self.assertIn('android:allowBackup="false"', self.manifest)

    def test_ports_match_the_protocol(self):
        protocol = (ROOT / "claude/docs/protocol.md").read_text()
        for port in ("9761", "30303"):
            self.assertIn(port, protocol)
            self.assertIn(f"port {port}", self.policy)

    def test_has_a_contact_and_a_date(self):
        self.assertIn("https://github.com/FlogFR/meredsp206/issues", self.policy)
        self.assertRegex(self.policy, r"Last updated: \d{4}-\d{2}-\d{2}\.")


if __name__ == "__main__":
    unittest.main()
