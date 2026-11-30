from pathlib import Path
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "patch_wolfssl.py"


class FakeNode:
  def __init__(self, path):
    self.path = path

  def srcnode(self):
    return self

  def get_abspath(self):
    return str(self.path)


class FakeEnv:
  def __init__(self, project, build):
    self.project = project
    self.build = build
    self.middleware = None

  def subst(self, value):
    return str(self.project if value == "$PROJECT_DIR" else self.build)

  def File(self, path):
    return Path(path)

  def AddBuildMiddleware(self, callback, pattern):
    self.middleware = (callback, pattern)


def load_script(env):
  namespace = {"__name__": "patch_wolfssl_test", "Import": lambda _name: None, "env": env}
  source = SCRIPT.read_text()
  exec(compile(source, str(SCRIPT), "exec"), namespace)
  return namespace


class WolfSslPatchMiddlewareTest(unittest.TestCase):
  def setUp(self):
    self.temp = tempfile.TemporaryDirectory(prefix="cp-wolfssl-")
    self.project = Path(self.temp.name) / "project"
    self.build = Path(self.temp.name) / "build"
    self.library = self.project / ".pio/libdeps/default/Arduino-wolfSSL"
    (self.library / "src/wolfssl/src").mkdir(parents=True)
    (self.library / "src/src").mkdir(parents=True)
    (self.library / "library.properties").write_text("name=Arduino-wolfSSL\nversion=5.7.2\n")
    sdk_client = self.project / "freeink-sdk/libs/network/SecureNet/src/SecureClient.cpp"
    sdk_client.parent.mkdir(parents=True)
    sdk_client.write_text("constexpr int kFullRecordCapacity = (1 << 14) + 256 + 64;\n")
    self.env = FakeEnv(self.project, self.build)
    self.module = load_script(self.env)

  def tearDown(self):
    self.temp.cleanup()

  def source(self):
    return self.module["SHRINK_BEFORE"] + "\n" + self.module["GROW_BEFORE"]

  def test_patches_normal_wolfssl_layout(self):
    source = self.library / "src/wolfssl/src/internal.c"
    source.write_text(self.source())
    callback, pattern = self.env.middleware
    self.assertEqual(pattern, "*internal.c")
    result = callback(self.env, FakeNode(source))
    target = self.build / "patched/wolfssl_internal.c"
    self.assertEqual(result, target)
    patched = target.read_text()
    self.assertIn("FREEINK_WOLFSSL_RETAIN_INPUT_BUFFER", patched)
    self.assertIn("FREEINK_WOLFSSL_RELEASE_EMPTY_INPUT_BUFFER", patched)

  def test_patches_installed_src_src_layout(self):
    source = self.library / "src/src/internal.c"
    source.write_text(self.source())
    callback, _pattern = self.env.middleware
    self.assertEqual(callback(self.env, FakeNode(source)), self.build / "patched/wolfssl_internal.c")

  def test_rejects_unexpected_internal_node_in_wolfssl(self):
    source = self.library / "src/wolfcrypt/src/internal.c"
    source.parent.mkdir(parents=True)
    source.write_text(self.source())
    callback, _pattern = self.env.middleware
    with self.assertRaises(RuntimeError):
      callback(self.env, FakeNode(source))

  def test_rejects_unexpected_source_contents_in_expected_node(self):
    source = self.library / "src/wolfssl/src/internal.c"
    source.write_text("/* no supported patch anchors */\n")
    callback, _pattern = self.env.middleware
    with self.assertRaises(RuntimeError):
      callback(self.env, FakeNode(source))


if __name__ == "__main__":
  unittest.main()
