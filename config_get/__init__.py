#!/usr/bin/env python3

# File: config_get/__init__.py
# Author: Hadi Cahyadi <cumulus13@gmail.com>
# Date: 2026-02-25
# Description: config-get: A robust, cross-platform configuration file locator and reader.
# Homepage: https://github.com/cumulus13/config-get
# License: MIT


from .core import ConfigGet, get_config_file
import traceback
from pathlib import Path
import os

def get_version():
    """
    Get the version of the ddf module.
    Version is taken from the __version__.py file if it exists.
    The content of __version__.py should be:
    version = "0.33"
    """
    try:
        version_file = Path(__file__).parent / "__version__.py"
        if version_file.is_file():
            with open(version_file, "r") as f:
                for line in f:
                    if line.strip().startswith("version"):
                        parts = line.split("=")
                        if len(parts) == 2:
                            return parts[1].strip().strip('"').strip("'")
    except Exception as e:
        if os.getenv('TRACEBACK') and os.getenv('TRACEBACK') in ['1', 'true', 'True']:
            print(traceback.format_exc())
        else:
            print(f"ERROR: {e}")

    return "1.0.0"

__version__ = get_version()
__author__ = "Hadi Cahyadi"
__email__ = "cumulus13@gmail.com"
__url__ = "https://github.com/cumulus13/config-get"

__all__ = ["ConfigGet", "get_config_file"]
