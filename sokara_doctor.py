"""
sokara_doctor.py
Master CLI and Standalone Diagnostic Toolkit for Sokara Boost Radeon.

Usage:
  python sokara_doctor.py               # Full system audit and diagnostic export
  python sokara_doctor.py --scan        # Integrity scan only
  python sokara_doctor.py --live        # Live hardware & pipeline status
  python sokara_doctor.py --triage      # Error triage & log analysis
  python sokara_doctor.py --repair      # Execute automated self-repairs
  python sokara_doctor.py --heal        # Real-time liveness & drift self-healing
  python sokara_doctor.py --clipboard   # Copy comprehensive AI Debug Prompt to clipboard
  python sokara_doctor.py --export      # Export JSON and Markdown bundles
"""
import os
import sys

# Ensure project root is in sys.path
project_root = os.path.dirname(os.path.abspath(__file__))
if project_root not in sys.path:
    sys.path.insert(0, project_root)

import core
from core.sokara_doctor import main, SokaraDoctor

if __name__ == "__main__":
    main()
