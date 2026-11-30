from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "patch_securenet.py"


def load_patch_module():
  source = SCRIPT.read_text().split('\nif "Import" in globals():', 1)[0]
  namespace = {"__name__": "patch_securenet_test"}
  exec(compile(source, str(SCRIPT), "exec"), namespace)
  return namespace


def git(sdk, *args):
  return subprocess.run(
      ["git", "-C", str(sdk), *args], check=True, capture_output=True, text=True
  ).stdout.strip()


class SecureNetCommittedPatchTest(unittest.TestCase):
  def setUp(self):
    self.temp = tempfile.TemporaryDirectory(prefix="cp-securenet-")
    self.sdk = Path(self.temp.name) / "freeink-sdk"
    self.securenet = self.sdk / "libs" / "network" / "SecureNet"
    (self.securenet / "include").mkdir(parents=True)
    self.listed = self.securenet / "include" / "SecureClient.h"
    self.unlisted = self.securenet / "include" / "FetchOrigin.h"
    self.listed.write_text("listed\n")
    self.unlisted.write_text("origin\n")
    git(self.sdk, "init", "-q")
    git(self.sdk, "add", ".")
    git(self.sdk, "-c", "user.name=Test", "-c", "user.email=test@example.com",
        "commit", "-qm", "fixture")
    self.module = load_patch_module()
    self.module["COMMITTED_PATCHED_SDK"] = git(self.sdk, "rev-parse", "HEAD")
    self.module["COMMITTED_PATCHED_FILES"] = {
        "libs/network/SecureNet/include/SecureClient.h": self.module["digest"](self.listed)
    }

  def tearDown(self):
    self.temp.cleanup()

  def test_accepts_exact_committed_patch(self):
    self.assertTrue(self.module["committed_patch_applied"](self.sdk))

  def test_rejects_modified_unlisted_securenet_file(self):
    self.unlisted.write_text("modified origin\n")
    self.assertFalse(self.module["committed_patch_applied"](self.sdk))

  def test_rejects_untracked_securenet_file(self):
    (self.securenet / "include" / "Untracked.h").write_text("untracked\n")
    self.assertFalse(self.module["committed_patch_applied"](self.sdk))

  def test_ignores_dirt_outside_securenet(self):
    (self.sdk / "unrelated.txt").write_text("unrelated\n")
    self.assertTrue(self.module["committed_patch_applied"](self.sdk))


class SecureNetPinTest(unittest.TestCase):
  def test_committed_patch_revision_matches_sdk_gitlink(self):
    module = load_patch_module()
    pinned = git(ROOT, "rev-parse", "HEAD:freeink-sdk")
    self.assertEqual(module["COMMITTED_PATCHED_SDK"], pinned)


if __name__ == "__main__":
  unittest.main()
