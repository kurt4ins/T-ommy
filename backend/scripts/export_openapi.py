"""Writes the OpenAPI description to docs/api/openapi.json. Run with `make openapi`."""

import json
import os
from pathlib import Path

# The schema does not depend on the environment; this only avoids touching Redis on import.
os.environ.setdefault("TNAV_ENVIRONMENT", "test")

from tnavigator.app import create_app

TARGET = Path(__file__).resolve().parents[2] / "docs" / "api" / "openapi.json"


def main() -> None:
    schema = create_app().openapi_schema.to_schema()
    TARGET.parent.mkdir(parents=True, exist_ok=True)
    TARGET.write_text(json.dumps(schema, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
    print(f"Wrote {TARGET}")  # noqa: T201


if __name__ == "__main__":
    main()
