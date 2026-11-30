"""Repository hygiene: the committed credentials template must never hold a value.

GitHub Pages publishes the repository root, so any committed file is reachable
from the public site. These checks keep real keys out of tracked files.
"""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


class CredentialTemplateTests(unittest.TestCase):
    def test_template_exists_and_every_setting_is_blank(self):
        template = ROOT / ".env.example"
        self.assertTrue(template.is_file(), ".env.example is the only tracked credentials template")
        names = []
        for number, line in enumerate(template.read_text(encoding="utf-8").splitlines(), 1):
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            name, separator, value = stripped.partition("=")
            self.assertEqual(separator, "=", f".env.example line {number} is not NAME=")
            self.assertEqual(value.strip(), "", f".env.example line {number} ({name}) must stay blank")
            names.append(name.strip())
        for required in ("OPENAI_API_KEY", "ANTHROPIC_API_KEY", "DEEPSEEK_API_KEY", "ARK_API_KEY"):
            self.assertIn(required, names)

    def test_local_credential_files_are_ignored(self):
        rules = [line.strip() for line in (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()]
        self.assertIn(".env", rules)
        self.assertIn(".env.*", rules)
        self.assertIn("!/.env.example", rules)
        self.assertNotIn("!/.env", rules)


if __name__ == "__main__":
    unittest.main()
