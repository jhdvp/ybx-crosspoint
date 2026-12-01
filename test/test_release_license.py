"""Source package references must match the installed dependency version."""

import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch


spec = importlib.util.spec_from_file_location(
    "release_license", Path(__file__).resolve().parents[1] / "scripts/build_release_license.py"
)
release_license = importlib.util.module_from_spec(spec)
spec.loader.exec_module(release_license)


class SourceReferenceTest(unittest.TestCase):
    def test_registry_source_uses_installed_version(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary)
            (path / ".piopm").write_text(json.dumps({
                "name": "Arduino-wolfSSL", "version": "5.7.2",
                "spec": {"owner": "wolfssl", "uri": None},
            }))
            self.assertEqual(
                release_license.source_reference(path),
                "https://dl.registry.platformio.org/download/wolfssl/library/"
                "Arduino-wolfSSL/5.7.2/Arduino-wolfSSL-5.7.2.tar.gz",
            )

    def test_framework_source_preserves_exact_archive_url(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary)
            source_url = "https://example.org/core-3.3.11.tar.xz"
            (path / ".piopm").write_text(json.dumps({"spec": {"uri": source_url}}))
            self.assertEqual(release_license.source_reference(path), source_url)

    def test_missing_metadata_does_not_silently_omit_source(self):
        with tempfile.TemporaryDirectory() as temporary:
            with self.assertRaisesRegex(ValueError, "Missing source package metadata"):
                release_license.source_reference(Path(temporary))

    def test_sdk_mismatch_does_not_label_unrelated_sources_as_corresponding(self):
        with patch.object(release_license, "git", side_effect=["reader-sha", "pinned-sdk", "other-sdk"]):
            with self.assertRaisesRegex(ValueError, "SDK checkout differs"):
                release_license.build_license("default", "owner/reader", Path("packages"))


def sdk_with_carried_notices(directory: Path) -> Path:
    """A pinned-SDK checkout as the firmware build leaves it: the notices of the SDK
    itself are present, the Lucide set stays an uninitialized nested submodule."""
    (directory / "LICENSE").write_text("SDK MIT notice\n")
    (directory / "NOTICE").write_text("SDK notice\n")
    (directory / ".gitmodules").write_text(
        '[submodule "libs/assets/Icons/lucide"]\n'
        "\tpath = libs/assets/Icons/lucide\n"
        "\turl = https://github.com/lucide-icons/lucide\n",
        encoding="utf-8",
    )
    freetype = directory / "libs/font/FreeInkFont/third_party/freetype"
    freetype.mkdir(parents=True)
    (freetype / "LICENSE.TXT").write_text("FreeType FTL\n")
    (freetype / "FTL.TXT").write_text("FreeType GPL\n")
    return directory


def sdk_git(*args: str) -> str:
    if "ls-files" in args and args[-1] == "libs/assets/Icons/lucide":
        return "160000 c81680e066f45b640743ca78ae36cdedda3f0318 0\tlibs/assets/Icons/lucide"
    return ""


class SdkNoticeTest(unittest.TestCase):
    def test_notice_absent_from_the_checkout_is_recorded_with_its_source(self):
        with tempfile.TemporaryDirectory() as temporary:
            sdk = sdk_with_carried_notices(Path(temporary))
            with patch.object(release_license, "git", side_effect=sdk_git):
                text = release_license.sdk_notices(sdk)
        self.assertIn("FreeInk SDK/LICENSE", text)
        self.assertIn("SDK MIT notice", text)
        self.assertIn("libs/assets/Icons/lucide/LICENSE (absent)", text)
        self.assertIn("nested submodule of the SDK: https://github.com/lucide-icons/lucide at "
                      "c81680e066f45b640743ca78ae36cdedda3f0318", text)
        self.assertIn("blob/c81680e066f45b640743ca78ae36cdedda3f0318/LICENSE", text)

    def test_strict_mode_refuses_an_incomplete_notice_collection(self):
        with tempfile.TemporaryDirectory() as temporary:
            sdk = sdk_with_carried_notices(Path(temporary))
            with patch.object(release_license, "git", side_effect=sdk_git):
                with self.assertRaisesRegex(ValueError, "libs/assets/Icons/lucide/LICENSE"):
                    release_license.sdk_notices(sdk, strict=True)

    def test_a_missing_file_that_is_not_a_submodule_still_says_so(self):
        with tempfile.TemporaryDirectory() as temporary:
            sdk = sdk_with_carried_notices(Path(temporary))
            (sdk / "NOTICE").unlink()
            with patch.object(release_license, "git", return_value=""):
                text = release_license.sdk_notices(sdk)
        self.assertIn("FreeInk SDK/NOTICE (absent)", text)
        self.assertIn("Identify its upstream source and license before publishing", text)


if __name__ == "__main__":
    unittest.main()
