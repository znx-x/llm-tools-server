# config.py
"""
Allowed directories for the filesystem tool.
"""

import os
import pathlib

ALLOWED_DIRECTORIES = [
    str(pathlib.Path(os.path.expanduser("~/tmp")).resolve())
]