"""Google Play listing texts (android/store/listing/) and the privacy policy (PRIVACY.md)."""
import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
LISTING = ROOT / "android/store/listing"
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
