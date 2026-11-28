"""Write backend/openapi.json. Run from backend/:  python -m scripts.export_openapi"""

import json
from pathlib import Path

from app.core.config import Settings
from app.main import create_app

SNAPSHOT = Path(__file__).parents[1] / "openapi.json"

if __name__ == "__main__":
    document = create_app(Settings()).openapi()
    SNAPSHOT.write_text(json.dumps(document, indent=2, ensure_ascii=False) + "\n")
