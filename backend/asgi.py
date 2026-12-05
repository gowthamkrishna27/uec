import sys
from pathlib import Path

# Allow `uvicorn asgi:app` when running with cwd=backend (e.g. Render Root Directory = backend).
ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from backend.main import app  # noqa: E402, F401
