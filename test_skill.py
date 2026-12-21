import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

GENERATOR = (
    Path(__file__).parent / ".agents/skills/setup-swe-search/scripts/create_skill.py"
)


class SkillTests(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def generate(self, profile, *args):
        return subprocess.run(
            [sys.executable, GENERATOR, *args],
            input=profile,
            text=True,
            capture_output=True,
            env={**os.environ, "CODEX_HOME": str(self.home)},
            cwd=self.home,
        )

    def test_creates_standalone_skill_and_preserves_existing_profile(self):
        profile = "Remote in Canada.\nPrefer C++ and a base salary of $120k or more."
        result = self.generate(profile)
        self.assertEqual(result.returncode, 0, result.stderr)
        path = self.home / "skills/source-swe-jobs/SKILL.md"
        skill = path.read_text(encoding="utf-8")
        self.assertIn("name: source-swe-jobs\n", skill)
        self.assertIn(profile, skill)
        self.assertIn("has_applied", skill)
        self.assertNotIn("{{", skill)
        self.assertNotEqual(self.generate("Different profile").returncode, 0)
        self.assertEqual(path.read_text(encoding="utf-8"), skill)

    def test_rejects_empty_profiles_and_unsafe_names(self):
        self.assertNotEqual(self.generate("  ").returncode, 0)
        self.assertNotEqual(self.generate("Backend", "../escape").returncode, 0)
        self.assertFalse(list(self.home.iterdir()))
