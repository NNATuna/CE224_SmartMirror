"""Filesystem locations shared by backend modules."""

from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = BACKEND_DIR.parent
DATA_DIR = BACKEND_DIR / "data"
MODELS_DIR = BACKEND_DIR / "models"
MANUAL_TEST_DIR = PROJECT_ROOT / "verification" / "manual"
MUSIC_DIR = str(PROJECT_ROOT / "frontend" / "modules" / "MMM-StateControl" / "music")


def model_path(value):
    """Resolve configured model paths relative to the checkout."""
    path = Path(value).expanduser()
    candidate = PROJECT_ROOT / path
    if candidate.is_relative_to(PROJECT_ROOT / "models") and not candidate.exists():
        return BACKEND_DIR / candidate.relative_to(PROJECT_ROOT)
    return candidate
