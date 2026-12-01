"""Host checks for scripts/package_release.py.

They hold the packaging contracts: the board table against `platformio.ini`, the
application/factory swap guard, the SDK source states packaging is allowed to describe,
and the claims of every generated document. A release note may not state anything the
recorded source state does not support.
"""
import configparser
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import package_release  # noqa: E402
from package_release import (  # noqa: E402
    PackagingError,
    classify_application_image,
    classify_factory_image,
    esp_image_info,
    release_info_text,
    release_notes_text,
)

BOARD_TAG_MAGIC = b"CROSSPOINT-BOARD-V1:"
STAGES = [name for name, _ in package_release.patch_securenet.STAGES]
STAGE_IDS = "/".join(name.split("-")[0] for name in STAGES)
PARTITION_TABLE_OFFSET = package_release.PARTITION_TABLE_OFFSET
PATCHED_STATE = {
    "commit": "0" * 40,
    "short_commit": "0000000",
    "branch": "ybx/test",
    "tags": "(none)",
    "sdk_pin": "6a208c0c" + "0" * 32,
    "sdk_state": "patched",
    "sdk_patches": list(STAGES),
    "sdk_description": f"SDK pin 6a208c0c + reviewed YBX patch series {STAGE_IDS} applied",
    "platform": "https://example.org/platform-espressif32.zip",
    "core": "PlatformIO Core, version 6.1.19",
    "rebuilt": True,
}
PRISTINE_STATE = {**PATCHED_STATE, "sdk_state": "pristine", "sdk_patches": [],
                  "sdk_description": "SDK pin 6a208c0c, no YBX patch series applied", "rebuilt": False}


def release_field(document: str, name: str) -> str:
    """Value of a `release-info` field; the label column is space-padded."""
    for line in document.splitlines():
        label, separator, value = line.partition(":")
        if separator and label.strip() == name:
            return value.strip()
    raise AssertionError(f"{name!r} is not a field of the release info")


def _tag_blob(*tags):
    return b"".join(BOARD_TAG_MAGIC + tag.encode("ascii") + b";" for tag in tags)


def _esp_image(chip_id, payload, *, segments=1):
    """A byte string `esp_image_info` reads back as one complete image whose declared
    length equals the file length: 24-byte header, `segments` 8-byte segment headers
    (all bytes in the last one), then the 16-byte aligned checksum padding."""
    header = bytearray(24)
    header[0] = 0xE9
    header[1] = segments
    header[12:14] = chip_id.to_bytes(2, "little")
    header[23] = 0  # no appended SHA-256 trailer
    body = bytearray(header)
    position = 24
    for index in range(segments):
        seg_len = len(payload) if index == segments - 1 else 0
        segment_header = bytearray(8)
        segment_header[4:8] = seg_len.to_bytes(4, "little")
        body += segment_header
        position += 8
        if index == segments - 1:
            body += payload
            position += seg_len
    body += b"\xFF" * (((position + 16) & ~15) - position)
    return bytes(body)


def app_image(chip, board_tag):
    """A complete application image for `chip` carrying exactly one `board_tag`."""
    blob = _tag_blob(board_tag)
    return _esp_image(package_release.CHIP_IDS[chip], blob + b"\xAA" * (65536 - len(blob)))


def boot_image(chip):
    """A valid small image for `chip`: stands in for a merged blob's bootloader."""
    return _esp_image(package_release.CHIP_IDS[chip], b"\x00" * 256)


def partition_table():
    """What `merge_bin` writes at the table offset: an entry that starts with the magic
    the swap guard reads back before trusting any printed offset."""
    return package_release.PARTITION_TABLE_MAGIC + b"\x00" * 62


def merged_factory(app_bytes, boot_bytes, parts_bytes, app_offset):
    """What esptool merge_bin produces: bootloader at 0x0, the table at 0x8000, the
    application at its offset, 0xFF filler across the gaps."""
    blob = bytearray(b"\xFF" * (app_offset + len(app_bytes)))
    blob[0:len(boot_bytes)] = boot_bytes
    blob[PARTITION_TABLE_OFFSET:PARTITION_TABLE_OFFSET + len(parts_bytes)] = parts_bytes
    blob[app_offset:app_offset + len(app_bytes)] = app_bytes
    return bytes(blob)


def fake_merge(esptool, board, boot, parts, app, app_offset, destination):
    Path(destination).write_bytes(merged_factory(Path(app).read_bytes(), Path(boot).read_bytes(),
                                                 Path(parts).read_bytes(), app_offset))


def board_by_suffix(suffix):
    return next(item for item in package_release.BOARDS if item.asset_suffix == suffix)


def init_repo(root: Path) -> None:
    """A committed repository with one tracked file, for the working-tree checks."""
    def git(*args):
        subprocess.run(["git", *args], cwd=root, check=True, capture_output=True, text=True)

    git("init", "-q")
    git("config", "user.email", "test@example.invalid")
    git("config", "user.name", "test")
    (root / "tracked.txt").write_text("base\n", encoding="utf-8")
    (root / "src").mkdir()
    (root / "src" / "keep.cpp").write_text("base\n", encoding="utf-8")
    git("add", "tracked.txt", "src/keep.cpp")
    git("commit", "-qm", "base")


def fake_sdk(root: Path) -> Path:
    """A directory that reads as a submodule checkout, for the patch-state checks."""
    sdk = root / "freeink-sdk"
    sdk.mkdir(exist_ok=True)
    (sdk / ".git").write_text("gitdir: elsewhere\n", encoding="utf-8")
    return sdk


class BoardDeclarationTest(unittest.TestCase):
    def test_declared_chip_matches_the_environment_mcu(self):
        ini = configparser.ConfigParser()
        ini.read(ROOT / "platformio.ini", encoding="utf-8")
        for board in package_release.BOARDS:
            section = "env:" + board.env
            self.assertTrue(ini.has_section(section), f"{section} is not a release environment")
            mcu = ini.get(section, "board_build.mcu", fallback=None)
            if mcu is not None:
                self.assertEqual(board.esptool_chip, mcu, f"{board.env} builds {mcu}")

    def test_picco_is_the_esp32s3_image_its_environment_builds(self):
        # The loop above only checks boards BOARDS still lists, so the one profile whose
        # chip is easy to inherit from the ESP32-C3 baseline is named explicitly.
        self.assertEqual(board_by_suffix("picco").esptool_chip, "esp32s3")


class FactorySwapGuardTest(unittest.TestCase):
    def test_factory_blob_is_refused_as_application_by_its_length(self):
        # The board's real chip id is passed so the declared-length mismatch is the only
        # reason the application check can refuse the blob.
        for chip, tag in (("esp32c3", "x4"), ("esp32s3", "x4pro")):
            with self.subTest(chip=chip):
                app = app_image(chip, tag)
                blob = merged_factory(app, boot_image(chip), partition_table(), 0x10000)
                self.assertEqual(esp_image_info(blob)["chip_id"], package_release.CHIP_IDS[chip])
                with self.assertRaises(PackagingError) as caught:
                    classify_application_image(blob, tag, chip)
                self.assertIn("length mismatch", str(caught.exception))

    def test_an_incidental_chip_mismatch_is_not_the_reason(self):
        app = app_image("esp32s3", "x4pro")
        blob = merged_factory(app, boot_image("esp32s3"), partition_table(), 0x10000)
        with self.assertRaises(PackagingError) as caught:
            classify_application_image(blob, "x4pro", "esp32c3")
        self.assertIn("chip id", str(caught.exception))

    def test_swap_guard_accepts_a_real_merge_for_its_own_chip(self):
        for chip, tag in (("esp32c3", "x4"), ("esp32s3", "x4pro")):
            with self.subTest(chip=chip):
                app = app_image(chip, tag)
                blob = merged_factory(app, boot_image(chip), partition_table(), 0x10000)
                classify_factory_image(blob, app, chip, 0x10000)

    def test_swap_guard_refuses_a_merge_without_a_partition_table_at_its_offset(self):
        # The notes print the otadata and app offsets that this same table implies, so a
        # blob merged against another layout must not pass as publishable.
        app = app_image("esp32s3", "x4pro")
        blob = bytearray(merged_factory(app, boot_image("esp32s3"), partition_table(), 0x10000))
        blob[PARTITION_TABLE_OFFSET:PARTITION_TABLE_OFFSET + 2] = b"\x00\x00"
        with self.assertRaises(PackagingError) as caught:
            classify_factory_image(bytes(blob), app, "esp32s3", 0x10000)
        self.assertIn("no partition table", str(caught.exception))

    def test_swap_guard_refuses_a_factory_blob_that_is_a_valid_application(self):
        # The length rule is the guard that cannot be satisfied by an application image,
        # whatever its bytes hold.
        app = bytearray(app_image("esp32s3", "x4pro"))
        app[PARTITION_TABLE_OFFSET:PARTITION_TABLE_OFFSET + 2] = package_release.PARTITION_TABLE_MAGIC
        with self.assertRaises(PackagingError) as caught:
            classify_factory_image(bytes(app), bytes(app), "esp32s3", 0)
        self.assertIn("asset names could be swapped", str(caught.exception))

    def test_swap_guard_refuses_a_merge_for_other_silicon(self):
        app = app_image("esp32s3", "x4pro")
        blob = merged_factory(app, boot_image("esp32s3"), partition_table(), 0x10000)
        with self.assertRaises(PackagingError) as caught:
            classify_factory_image(blob, app, "esp32c3", 0x10000)
        self.assertIn("swap guard cannot be exercised", str(caught.exception))


class PartitionAddressTest(unittest.TestCase):
    def test_a_decimal_offset_is_refused_rather_than_read_as_hex(self):
        cases = (
            ("app0, app, ota_0, 65536, 0x640000,\notadata, data, ota, 0xe000, 0x2000,\n",
             "app ota_0 offset", package_release.app_partition_offset),
            ("app0, app, ota_0, 0x10000, 0x640000,\notadata, data, ota, 57344, 0x2000,\n",
             "otadata offset", package_release.otadata_region),
        )
        for text, field, reader in cases:
            with self.subTest(field=field):
                with tempfile.TemporaryDirectory(prefix="ybx-partitions-") as directory:
                    table = Path(directory) / "partitions.csv"
                    table.write_text(text, encoding="utf-8")
                    with self.assertRaisesRegex(PackagingError, field):
                        reader(table)

    def test_the_real_tables_are_readable(self):
        for board in package_release.BOARDS:
            with self.subTest(board=board.asset_suffix):
                table = ROOT / board.partitions
                self.assertGreater(package_release.app_partition_offset(table), 0)
                offset, size = package_release.otadata_region(table)
                self.assertGreater(offset, 0)
                self.assertGreater(size, 0)


class ProvenanceTest(unittest.TestCase):
    def test_an_unreachable_platformio_core_is_recorded_not_fatal(self):
        for command in (["/nonexistent/penv/bin/pio"], ["definitely-not-on-this-path"]):
            with self.subTest(core=command[0]):
                with mock.patch.object(package_release, "pio_command", return_value=command):
                    self.assertEqual(package_release.platformio_core_version(),
                                     "PlatformIO Core not on PATH")

    def test_pin_is_read_from_the_described_submodule_line(self):
        raw = " 6a208c0c46cce99bafa334bc4f171f5e558c5195 freeink-sdk (remotes/origin/feat/boox-picco-195-g6a208c0)"
        self.assertEqual(package_release.sdk_pin_from_submodule_status(raw),
                         "6a208c0c46cce99bafa334bc4f171f5e558c5195")

    def test_a_submodule_that_is_not_the_recorded_revision_is_refused(self):
        for marker in ("-", "+", "U"):
            with self.subTest(marker=marker):
                raw = f" {marker}6a208c0c46cce99bafa334bc4f171f5e558c5195 freeink-sdk".lstrip()
                with self.assertRaisesRegex(PackagingError, "not at the pinned revision"):
                    package_release.sdk_pin_from_submodule_status(raw)

    def test_a_missing_submodule_line_is_refused(self):
        with self.assertRaisesRegex(PackagingError, "state could not be read"):
            package_release.sdk_pin_from_submodule_status(" abcdef0123456789abcdef0123456789abcdef01 other/path")

    def test_the_recorded_pin_is_read_from_the_gitlink(self):
        pin = "6a208c0c" + "0" * 32
        self.assertEqual(package_release.recorded_sdk_pin(f"160000 commit {pin}\tfreeink-sdk"), pin)
        for line in ("", "100644 blob abc123\tfreeink-sdk"):
            with self.subTest(line=line):
                with self.assertRaisesRegex(PackagingError, "no freeink-sdk submodule commit"):
                    package_release.recorded_sdk_pin(line)

    def test_only_the_sdk_dirt_is_excluded_from_the_cleanliness_check(self):
        with tempfile.TemporaryDirectory(prefix="ybx-tree-") as directory:
            root = Path(directory)
            init_repo(root)
            sdk = root / "freeink-sdk"
            (sdk / "libs" / "display").mkdir(parents=True)
            (sdk / "libs" / "display" / "Panel.cpp").write_text("patched\n", encoding="utf-8")
            (root / "src" / "untracked.cpp").write_text("work\n", encoding="utf-8")
            # The submodule's untracked directory must not hide the outside change, and
            # must not be reported as one either.
            self.assertEqual(package_release.unrelated_changes(root), ["?? src/untracked.cpp"])

    def test_a_clean_tree_reports_nothing(self):
        with tempfile.TemporaryDirectory(prefix="ybx-tree-") as directory:
            root = Path(directory)
            init_repo(root)
            self.assertEqual(package_release.unrelated_changes(root), [])

    def test_the_reviewed_series_alone_is_the_patched_state(self):
        files = sorted({relative for _, stage in package_release.patch_securenet.STAGES
                        for relative, _, _ in stage})
        status = "".join(f" M {name}\0" for name in files)
        completed = subprocess.CompletedProcess(args=["git"], returncode=0, stdout=status, stderr="")
        with tempfile.TemporaryDirectory(prefix="ybx-sdk-state-") as directory:
            root = Path(directory)
            fake_sdk(root)
            with mock.patch.object(package_release.patch_securenet, "applied_stages",
                                   return_value=len(STAGES)), \
                    mock.patch.object(package_release.subprocess, "run", return_value=completed):
                self.assertEqual(package_release.sdk_patch_state(root), ("patched", STAGES))

    def test_a_partially_applied_series_is_refused(self):
        with tempfile.TemporaryDirectory(prefix="ybx-sdk-state-") as directory:
            root = Path(directory)
            fake_sdk(root)
            with mock.patch.object(package_release.patch_securenet, "applied_stages", return_value=1):
                with self.assertRaisesRegex(PackagingError, "partially applied patch series"):
                    package_release.sdk_patch_state(root)

    def test_changes_outside_the_reviewed_series_are_refused(self):
        with tempfile.TemporaryDirectory(prefix="ybx-sdk-state-") as directory:
            root = Path(directory)
            fake_sdk(root)
            completed = subprocess.CompletedProcess(args=["git"], returncode=0,
                                                    stdout=" M libs/display/Panel.cpp\0", stderr="")
            with mock.patch.object(package_release.patch_securenet, "applied_stages", return_value=0), \
                    mock.patch.object(package_release.subprocess, "run", return_value=completed):
                with self.assertRaisesRegex(PackagingError, "outside the reviewed patch series"):
                    package_release.sdk_patch_state(root)

    def test_a_renamed_sdk_file_names_its_new_path_and_is_refused(self):
        with tempfile.TemporaryDirectory(prefix="ybx-sdk-state-") as directory:
            root = Path(directory)
            fake_sdk(root)
            # `git status -z` prints the rename target in the record and the source path
            # in the record that follows it.
            completed = subprocess.CompletedProcess(
                args=["git"], returncode=0,
                stdout="R  libs/display/Panel.cpp\0libs/display/Panel.old.cpp\0", stderr="")
            with mock.patch.object(package_release.patch_securenet, "applied_stages", return_value=0), \
                    mock.patch.object(package_release.subprocess, "run", return_value=completed):
                with self.assertRaisesRegex(PackagingError, r"outside the reviewed patch series: "
                                            r"libs/display/Panel\.cpp"):
                    package_release.sdk_patch_state(root)

    def test_a_rename_into_a_series_path_is_the_series_not_extra_dirt(self):
        # The source half of the rename is git's record of the same content moving, not a
        # second change; only the digests of the series files say what the tree holds.
        with tempfile.TemporaryDirectory(prefix="ybx-sdk-state-") as directory:
            root = Path(directory)
            fake_sdk(root)
            completed = subprocess.CompletedProcess(
                args=["git"], returncode=0,
                stdout="R  libs/network/SecureNet/src/SecureClient.cpp"
                       "\0libs/network/SecureNet/src/SecureClient.vendor.cpp\0",
                stderr="")
            with mock.patch.object(package_release.patch_securenet, "applied_stages",
                                   return_value=len(STAGES)), \
                    mock.patch.object(package_release.subprocess, "run", return_value=completed):
                self.assertEqual(package_release.sdk_patch_state(root), ("patched", STAGES))

    def test_a_real_git_rename_is_read_from_the_target_path(self):
        # The records above are hand-written; this one is what git itself prints, so the
        # column layout the parser assumes is git's, not the test's.
        with tempfile.TemporaryDirectory(prefix="ybx-sdk-state-") as directory:
            root = Path(directory)
            sdk = root / "freeink-sdk"
            (sdk / "libs/display").mkdir(parents=True)
            (sdk / "libs/display/Panel.cpp").write_text("panel\n", encoding="utf-8")
            for command in (["init", "-q"],
                            ["-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "--allow-empty",
                             "-m", "base"],
                            ["add", "libs/display/Panel.cpp"],
                            ["-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "-m", "panel"],
                            ["mv", "libs/display/Panel.cpp", "libs/display/PanelOld.cpp"]):
                subprocess.run(["git", *command], cwd=sdk, check=True, capture_output=True)
            with mock.patch.object(package_release.patch_securenet, "applied_stages", return_value=0):
                with self.assertRaisesRegex(PackagingError, r"outside the reviewed patch series: "
                                            r"libs/display/PanelOld\.cpp"):
                    package_release.sdk_patch_state(root)

    def test_a_status_record_that_is_not_xy_space_path_is_refused(self):
        for stdout in ("R\tlibs/display/Panel.cpp\0", "R  \0", "libs/display/Panel.cpp\0"):
            with self.subTest(stdout=stdout):
                completed = subprocess.CompletedProcess(args=["git"], returncode=0, stdout=stdout, stderr="")
                with tempfile.TemporaryDirectory(prefix="ybx-sdk-state-") as directory:
                    root = Path(directory)
                    fake_sdk(root)
                    with mock.patch.object(package_release.patch_securenet, "applied_stages",
                                           return_value=len(STAGES)), \
                            mock.patch.object(package_release.subprocess, "run", return_value=completed):
                        with self.assertRaisesRegex(PackagingError, "cannot be parsed"):
                            package_release.sdk_patch_state(root)

    @unittest.skipUnless((ROOT / "freeink-sdk" / ".git").exists(), "freeink-sdk is not checked out")
    def test_the_checked_out_sdk_sits_at_a_reviewed_boundary(self):
        # The same digest comparison the build's `pre:` hook performs, so packaging can
        # never describe a transport the compiler would have refused.
        state, patches = package_release.sdk_patch_state(ROOT)
        self.assertIn(state, ("patched", "pristine"))
        if state == "patched":
            self.assertEqual(patches, [name for name, _ in package_release.patch_securenet.STAGES])
            self.assertIn("0002-tls-verify.patch", patches)

    @unittest.skipUnless((ROOT / "freeink-sdk" / ".git").exists(), "freeink-sdk is not checked out")
    def test_a_committed_pin_is_a_reviewed_boundary(self):
        # The 2.1 pin carries the reconciled series as submodule commits, so its tree matches
        # no patch-asset boundary. Revision plus per-file hashes are the review, and the
        # classifier has to say so or packaging refuses to name a tree the compiler builds.
        sdk = ROOT / "freeink-sdk"
        if not package_release.patch_securenet.committed_patch_applied(sdk):
            self.skipTest("the checked-out SDK is not the committed patched pin")
        self.assertEqual(package_release.patch_securenet.applied_stages(sdk),
                         len(package_release.patch_securenet.STAGES))

    @unittest.skipUnless((ROOT / "freeink-sdk" / ".git").exists(), "freeink-sdk is not checked out")
    def test_the_checkout_and_HEAD_record_one_sdk_pin(self):
        # The gate that lets `--skip-build` repackage a verified tree: a moved or staged
        # gitlink would describe sources the compiled images did not use.
        def git(*args):
            return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True,
                                  check=True).stdout.strip()

        recorded = package_release.recorded_sdk_pin(git("ls-tree", "HEAD", "freeink-sdk"))
        self.assertEqual(recorded, package_release.sdk_pin_from_submodule_status(git("submodule", "status")))


class GeneratedDocumentTest(unittest.TestCase):
    def test_patched_sdk_is_never_recorded_as_unmodified(self):
        board = board_by_suffix("x4pro")
        info = release_info_text("2.0.1", "stable", board, [("a.bin", 10, "OTA application image")],
                                 PATCHED_STATE, "2026-11-12 00:00:00")
        self.assertEqual(release_field(info, "SDK unmodified"), "no")
        self.assertEqual(release_field(info, "SDK patch series"), ", ".join(STAGES))
        self.assertIn(f"reviewed YBX patch series {STAGE_IDS} applied", info)

    def test_a_pristine_sdk_is_recorded_as_unmodified(self):
        info = release_info_text("2.0.1", "stable", board_by_suffix("x4pro"), [], PRISTINE_STATE,
                                 "2026-11-12 00:00:00")
        self.assertEqual(release_field(info, "SDK unmodified"), "yes")
        self.assertEqual(release_field(info, "SDK patch series"), "(none applied)")

    def test_notes_record_the_patched_sdk_not_only_the_pin(self):
        notes = release_notes_text("2.0.1", "stable", board_by_suffix("x3-x4"), ("a.bin", 1, "b"),
                                   ("b.bin", 2, "c"), "", PATCHED_STATE)
        self.assertIn(f"SDK pin 6a208c0c + reviewed YBX patch series {STAGE_IDS} applied", notes)
        self.assertIn(PATCHED_STATE["sdk_pin"], notes)

    def test_reused_images_are_recorded_as_reused(self):
        # `--skip-build` repackages a verified build directory; the assets embed no commit,
        # so the documents are the only record of what this run did not compile.
        reused = {**PATCHED_STATE, "rebuilt": False}
        info = release_info_text("2.0.1", "stable", board_by_suffix("x4pro"), [], reused,
                                 "2026-11-12 00:00:00")
        self.assertIn("no (packaged from the existing build directory)",
                      release_field(info, "images rebuilt here"))
        notes = release_notes_text("2.0.1", "stable", board_by_suffix("x4pro"), ("a.bin", 1, "b"),
                                   ("b.bin", 2, "c"), "", reused)
        self.assertIn("reused from the existing build directory", notes)
        self.assertIn("not evidence of what compiled the binaries", notes)
        built = release_info_text("2.0.1", "stable", board_by_suffix("x4pro"), [], PATCHED_STATE,
                                 "2026-11-12 00:00:00")
        self.assertEqual(release_field(built, "images rebuilt here"), "yes")

    def test_notes_state_that_certificate_verification_is_enabled(self):
        for board in package_release.BOARDS:
            with self.subTest(board=board.asset_suffix):
                notes = release_notes_text("2.0.1", "stable", board, ("a.bin", 1, "b"), ("b.bin", 2, "c"), "",
                                           PATCHED_STATE)
                self.assertNotIn("verification is disabled", notes)
                self.assertNotIn("Проверка отключена", notes)
                self.assertIn("HTTPS certificate verification is enabled", notes)
                self.assertIn("WOLFSSL_VERIFY_PEER", notes)
                self.assertIn("Проверка HTTPS-сертификатов включена", notes)

    def test_pristine_notes_do_not_claim_certificate_verification(self):
        for board in package_release.BOARDS:
            with self.subTest(board=board.asset_suffix):
                notes = release_notes_text("2.0.1", "stable", board, ("a.bin", 1, "b"), ("b.bin", 2, "c"), "",
                                           PRISTINE_STATE)
                self.assertNotIn("HTTPS certificate verification is enabled", notes)
                self.assertNotIn("Проверка HTTPS-сертификатов включена", notes)
                self.assertIn("HTTPS certificate verification is **not** claimed", notes)

    def test_notes_say_the_build_is_not_hardware_tested(self):
        notes = release_notes_text("2.0.1", "stable", board_by_suffix("sticky"), ("a.bin", 1, "b"),
                                   ("b.bin", 2, "c"), "", PATCHED_STATE)
        self.assertIn("Not hardware-tested", notes)
        self.assertIn("Не проверено на оборудовании", notes)
        self.assertIn("HW-01..HW-16", notes)
        self.assertIn("docs/ybx-hardware-acceptance.md", notes)
        info = release_info_text("2.0.1", "stable", board_by_suffix("sticky"), [], PATCHED_STATE,
                                 "2026-11-12 00:00:00")
        self.assertIn("Not hardware-tested", info)

    def test_no_board_is_ready_while_the_acceptance_matrix_records_no_pass(self):
        document = (ROOT / "docs" / "ybx-hardware-acceptance.md").read_text(encoding="utf-8")
        recorded = document.count("☑") + document.count("- [x]") + document.count("- [X]")
        if recorded:
            self.skipTest("the acceptance matrix records hardware passes; board status is the owner's")
        for board in package_release.BOARDS:
            with self.subTest(board=board.asset_suffix):
                self.assertEqual(board.status, "pending")

    def test_notes_name_the_offsets_of_their_own_board(self):
        # Picco installs into the stock app slot, and the merge that produces its factory
        # blob writes nothing where the vendor NVS, otadata and recovery slot live, so its
        # notes may not recommend the 0x0 path the way an owned layout does.
        default_notes = release_notes_text("2.0.2", "stable", board_by_suffix("x3-x4"), ("a.bin", 1, "b"),
                                           ("b.bin", 2, "c"), "", PATCHED_STATE)
        self.assertIn("write_flash 0x10000", default_notes)
        self.assertIn("erase_region 0xE000 0x2000", default_notes)
        self.assertIn("First USB flash / recovery", default_notes)

        picco_notes = release_notes_text("2.0.2", "stable", board_by_suffix("picco"), ("a.bin", 1, "b"),
                                         ("b.bin", 2, "c"), "", PATCHED_STATE)
        self.assertIn("write_flash 0xE0000", picco_notes)
        self.assertIn("prefer the application image at 0xE0000", picco_notes)
        self.assertIn("blanks the vendor NVS, otadata and stock recovery partition", picco_notes)
        self.assertNotIn("First USB flash / recovery", picco_notes)
        self.assertNotIn("erase_region", picco_notes)
        self.assertNotIn("write_flash 0x10000", picco_notes)


class PackageEndToEndTest(unittest.TestCase):
    def run_package(self, board, chip, tag):
        original = package_release.merge_factory
        package_release.merge_factory = fake_merge
        try:
            with tempfile.TemporaryDirectory(prefix="ybx-package-") as directory:
                root = Path(directory)
                build_root = root / ".pio" / "build"
                artefacts = build_root / board.env
                artefacts.mkdir(parents=True)
                (artefacts / "firmware.bin").write_bytes(app_image(chip, tag))
                (artefacts / "bootloader.bin").write_bytes(boot_image(chip))
                (artefacts / "partitions.bin").write_bytes(partition_table())
                output = root / "dist"
                produced = package_release.package(board, "2.0.1", "stable", build_root, output, ["esptool"],
                                                   PATCHED_STATE, "2026-11-12 00:00:00")
                return output, produced, {path.name: path.read_bytes() for path in output.iterdir()}
        finally:
            package_release.merge_factory = original

    def test_package_writes_the_full_asset_set_for_every_profile_shape(self):
        # `package()` once read board.parent, which the frozen Board has no field for,
        # so it raised before writing anything. A real call is the only proof the
        # naming, offsets, checksums and documents line up.
        for suffix, chip, tag in (("x3-x4", "esp32c3", "x4"), ("x4pro", "esp32s3", "x4pro"),
                                  ("picco", "esp32s3", "picco")):
            with self.subTest(board=suffix):
                output, produced, files = self.run_package(board_by_suffix(suffix), chip, tag)
                self.assertEqual({path.name for path in produced},
                                 {f"ybx-2.0.1-{suffix}.bin", f"ybx-2.0.1-{suffix}-factory.bin"})
                self.assertEqual(set(files), {
                    f"ybx-2.0.1-{suffix}.bin", f"ybx-2.0.1-{suffix}-factory.bin",
                    f"SHA256SUMS-{suffix}.txt", f"release-info-{suffix}.txt", f"RELEASE_NOTES-{suffix}.md",
                })
                self.assertTrue(all(len(content) for content in files.values()))
                for line in files[f"SHA256SUMS-{suffix}.txt"].decode().splitlines():
                    digest, _, name = line.partition("  ")
                    self.assertEqual(len(digest), 64)
                    self.assertTrue(name.startswith(f"ybx-2.0.1-{suffix}"))
                info = files[f"release-info-{suffix}.txt"].decode()
                notes = files[f"RELEASE_NOTES-{suffix}.md"].decode()
                self.assertEqual(release_field(info, "SDK unmodified"), "no")
                self.assertIn("Not hardware-tested", notes)
                self.assertIn("WOLFSSL_VERIFY_PEER", notes)
                if suffix == "picco":
                    self.assertIn("write_flash 0xE0000", notes)
                    self.assertNotIn("erase_region", notes)
                else:
                    self.assertIn("erase_region 0xE000 0x2000", notes)

    def test_package_refuses_an_application_image_for_the_wrong_board_tag(self):
        board = board_by_suffix("x4c")
        original = package_release.merge_factory
        package_release.merge_factory = fake_merge
        try:
            with tempfile.TemporaryDirectory(prefix="ybx-package-") as directory:
                root = Path(directory)
                artefacts = root / ".pio" / "build" / board.env
                artefacts.mkdir(parents=True)
                (artefacts / "firmware.bin").write_bytes(app_image("esp32s3", "x4pro"))
                (artefacts / "bootloader.bin").write_bytes(boot_image("esp32s3"))
                (artefacts / "partitions.bin").write_bytes(partition_table())
                with self.assertRaisesRegex(PackagingError, "compatibility tag"):
                    package_release.package(board, "2.0.1", "stable", root / ".pio" / "build", root / "dist",
                                            ["esptool"], PATCHED_STATE, "2026-11-12 00:00:00")
        finally:
            package_release.merge_factory = original


if __name__ == "__main__":
    unittest.main()
