"""OfficeHub backend package."""

from __future__ import annotations

import os
import sys

if sys.platform == "win32" and hasattr(os, "add_dll_directory"):
    for _dll_dir in (sys.prefix, os.path.join(sys.prefix, "Scripts")):
        if os.path.isdir(_dll_dir):
            os.add_dll_directory(_dll_dir)
