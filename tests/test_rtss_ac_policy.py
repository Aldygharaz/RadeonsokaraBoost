"""
tests/test_rtss_ac_policy.py
Automated test suite verifying Round 7 Finding R7-12:
1. Identification of kernel anti-cheat systems (Vanguard, EAC, BattlEye, Ricochet, Javelin, ACE).
2. Routing protection: is_anti_cheat_protected returns True for kernel anti-cheat binaries.
3. Explicit opt-in override: force_profile_optin=True allows per-game opt-in.
4. Correct provider attribution string retrieval.
"""

import os
import sys
import unittest

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

os.environ["SOKARA_TEST"] = "1"

from core import ac_policy


class TestRTSSAntiCheatPolicy(unittest.TestCase):
    """Verifies kernel anti-cheat detection and routing policy."""

    def test_known_protected_binaries_identified(self):
        """Standard anti-cheat game binaries must be identified as protected."""
        test_cases = [
            ("VALORANT.exe", "Riot Vanguard"),
            ("r5apex.exe", "Easy Anti-Cheat"),
            ("FortniteClient-Win64-Shipping.exe", "Easy Anti-Cheat"),
            ("RainbowSix.exe", "BattlEye"),
            ("TslGame.exe", "BattlEye"),
            ("cod.exe", "Ricochet"),
            ("helldivers2.exe", "nProtect GameGuard / Javelin"),
            ("DeltaForce.exe", "Anti-Cheat Expert (ACE)"),
        ]

        for exe_name, expected_provider in test_cases:
            with self.subTest(exe=exe_name):
                self.assertTrue(
                    ac_policy.is_anti_cheat_protected(exe_name),
                    f"{exe_name} should be protected by anti-cheat",
                )
                provider = ac_policy.get_anti_cheat_provider(exe_name)
                self.assertIsNotNone(provider)
                self.assertIn(expected_provider.split()[0], provider)

    def test_unprotected_games_identified(self):
        """Single player or standard unprotected titles must not be flagged."""
        unprotected = [
            "Cyberpunk2077.exe",
            "witcher3.exe",
            "BaldursGate3.exe",
            "notepad.exe",
            "chrome.exe",
            # Negative substring collision cases (R8-04, R8-15)
            "vscode.exe",
            "rustdesk.exe",
            "discord.exe",
            "steam.exe",
        ]
        for exe_name in unprotected:
            with self.subTest(exe=exe_name):
                self.assertFalse(
                    ac_policy.is_anti_cheat_protected(exe_name),
                    f"{exe_name} should not be flagged as protected",
                )
                self.assertIsNone(
                    ac_policy.get_anti_cheat_provider(exe_name),
                    f"{exe_name} should not have an anti-cheat provider",
                )

    def test_explicit_optin_override(self):
        """User profile opt-in override allows bypassing the restriction."""
        self.assertTrue(ac_policy.is_anti_cheat_protected("DeltaForce.exe", profile_override=False))
        self.assertFalse(ac_policy.is_anti_cheat_protected("DeltaForce.exe", profile_override=True))
        self.assertTrue(ac_policy.is_anti_cheat_protected("VALORANT.exe", profile_override=False))
        self.assertFalse(ac_policy.is_anti_cheat_protected("VALORANT.exe", profile_override=True))


if __name__ == "__main__":
    unittest.main()
