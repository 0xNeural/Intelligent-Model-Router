#!/usr/bin/env python3
"""Entry point: `imr.py hook` for Claude Code, everything else for people."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

if __name__ == "__main__":
    if sys.argv[1:2] == ["hook"]:
        from imr.hooks import main
    else:
        from imr.cli import main
    sys.exit(main(sys.argv[1:]))
