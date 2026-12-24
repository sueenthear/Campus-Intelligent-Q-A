from __future__ import annotations

from backend.factory import create_app
from backend.qa_engine import CampusSearch

app = create_app()

__all__ = ["CampusSearch", "app", "create_app"]
