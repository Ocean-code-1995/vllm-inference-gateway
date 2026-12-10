"""Verify that Codex and Claude Code use the same project instructions and skills."""

import os
import re
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SKILLS = ROOT / ".agents/skills"


class SkillAlignmentTests(unittest.TestCase):
    """Check that both coding assistants see the same instructions and skills."""

    def test_shared_instructions(self) -> None:
        """Verify Claude imports the root Codex instructions.

        Returns:
            None. Failed expectations raise an assertion error.
        """
        instructions = (ROOT / "CLAUDE.md").read_text(encoding="utf-8")
        self.assertIn("@AGENTS.md", instructions.splitlines())
        self.assertTrue((ROOT / "AGENTS.md").is_file())

    def test_documented_skill_inventory(self) -> None:
        """Verify the documented inventory matches the canonical skills.

        Returns:
            None. Failed expectations raise an assertion error.
        """
        instructions = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
        documented = re.findall(
            r"\]\(\.agents/skills/([^/]+)/SKILL\.md\)", instructions
        )
        expected = {path.name for path in SKILLS.iterdir() if path.is_dir()}
        self.assertCountEqual(documented, expected)

    def test_claude_links_to_each_shared_skill(self) -> None:
        """Verify each Claude skill links to its matching canonical directory.

        Returns:
            None. Failed expectations raise an assertion error.
        """
        shared = {path.name for path in SKILLS.iterdir() if path.is_dir()}
        claude_skills = ROOT / ".claude/skills"
        exposed = {
            p.name for p in claude_skills.iterdir() if p.is_dir() or p.is_symlink()
        }
        self.assertSetEqual(exposed, shared)
        for name in sorted(shared):
            with self.subTest(skill=name):
                source = SKILLS / name
                link = claude_skills / name
                self.assertTrue((source / "SKILL.md").is_file(), str(source))
                self.assertTrue(link.is_symlink(), str(link))
                self.assertFalse(Path(os.readlink(link)).is_absolute(), str(link))
                self.assertEqual(link.resolve(strict=True), source.resolve(strict=True))


if __name__ == "__main__":
    unittest.main()
