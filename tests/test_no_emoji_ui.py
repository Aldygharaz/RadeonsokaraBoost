"""
tests/test_no_emoji_ui.py
Regression tests for T6: Absolute zero emoji policy in PyQt6 UI codebase.
Scans all ui/*.py files for emoji codepoint ranges:
- U+1F300 to U+1FAFF (Miscellaneous Symbols and Pictographs, Emoticons, Supplemental Symbols)
- U+2600 to U+27BF (Miscellaneous Symbols, Dingbats)
- U+2B50, U+FE0F (Stars, Variation Selectors)
Allowlist is strictly empty.
"""

import unittest
import glob
import os
import re

root_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class TestNoEmojiUI(unittest.TestCase):

    def test_zero_emojis_in_ui_directory(self):
        """Scans all ui/*.py files and asserts 0 emojis exist."""
        emoji_pattern = re.compile(r'[\U00010000-\U0010ffff\u2600-\u27bf\u2b50\ufe0f]')
        ui_files = glob.glob(os.path.join(root_dir, "ui", "*.py"))
        self.assertGreater(len(ui_files), 0, "No UI files found to scan!")

        violations = []
        for file_path in ui_files:
            rel_name = os.path.relpath(file_path, root_dir)
            with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
                for line_num, line in enumerate(f, 1):
                    matches = emoji_pattern.findall(line)
                    if matches:
                        violations.append({
                            "file": rel_name,
                            "line": line_num,
                            "codepoints": [f"U+{ord(c):04X}" for c in matches],
                            "snippet": line.strip()[:80]
                        })

        self.assertEqual(
            len(violations),
            0,
            f"Found {len(violations)} emoji violations in ui/*.py:\n" +
            "\n".join(f"  {v['file']}:{v['line']} ({','.join(v['codepoints'])}): {v['snippet']}" for v in violations)
        )


if __name__ == "__main__":
    unittest.main()
