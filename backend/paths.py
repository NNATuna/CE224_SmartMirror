"""Filesystem locations shared by backend modules."""

import os

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MUSIC_DIR = os.path.join(PROJECT_ROOT, "modules", "MMM-StateControl", "music")
