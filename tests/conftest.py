#!/usr/bin/env python3

# File: tests/conftest.py
# Author: Hadi Cahyadi <cumulus13@gmail.com>
# Date: 2026-02-25
# Description: Pytest configuration
# License: MIT

"""Pytest configuration."""
import sys
from pathlib import Path

# Ensure the package root is importable during testing without installation
sys.path.insert(0, str(Path(__file__).parent.parent))
