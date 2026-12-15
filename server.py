"""
FaceTrack Entrypoint Wrapper
----------------------------
Allows running via either:
  uvicorn backend.app.main:app --reload --port 8000
or legacy command:
  uvicorn server:app --reload --port 8000
"""

from backend.app.main import app  # noqa: F401
