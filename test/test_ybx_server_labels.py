"""Lock the displayed country for each existing persisted server-mode key."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from gen_i18n import parse_yaml_file


class ServerLabels(unittest.TestCase):
    def test_reader_server_menu_translations(self):
        for language, expected in [
            ("english", ["Auto", "Russia", "Czechia", "Portugal"]),
            ("russian", ["Авто", "Россия", "Чехия", "Португалия"]),
        ]:
            with self.subTest(language=language):
                entries = parse_yaml_file(str(ROOT / "lib/I18n/translations" / (language + ".yaml")))
                self.assertEqual([entries["STR_YBX_SERVER_" + key] for key in ("AUTO","MAIN","EU","PT")], expected)


if __name__ == "__main__":
    unittest.main()
