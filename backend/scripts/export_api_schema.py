#!/usr/bin/env python
"""Write frontend/api-schema.json, which the frontend's types are generated from.

Holds every model the API takes or returns, plus the WebSocket messages
(`app/schemas/ws.py`), which OpenAPI has no place for. Run it through
`pnpm run types:api` in frontend/, which goes on to write the TypeScript.
"""

import json
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

SCHEMA_FILE = BACKEND.parent / "frontend" / "api-schema.json"


def _trimmed(schema):
    """Drop what the TypeScript is better off without.

    `discriminator` makes openapi-typescript rewrite `type` fields, and Pydantic's
    titles ("Dateadded") only repeat the field names.
    """
    if isinstance(schema, dict):
        return {
            key: _trimmed(value)
            for key, value in schema.items()
            if key != "discriminator"
            and not (key == "title" and isinstance(value, str))
        }
    if isinstance(schema, list):
        return [_trimmed(item) for item in schema]
    return schema


def build_schema() -> dict:
    from pydantic.json_schema import models_json_schema

    from app.main import app
    from app.schemas.ws import CLIENT_MESSAGES, SERVER_MESSAGES

    _, messages = models_json_schema(
        [(model, "serialization") for model in SERVER_MESSAGES]
        + [(model, "validation") for model in CLIENT_MESSAGES],
        ref_template="#/components/schemas/{model}",
    )
    rest = app.openapi()["components"]["schemas"]
    models = {
        name: schema
        for name, schema in {**rest, **messages["$defs"]}.items()
        # FastAPI's own: file upload forms and the 422 body
        if not name.startswith("Body_")
        and name not in ("HTTPValidationError", "ValidationError")
    }
    return {
        "openapi": "3.1.0",
        "info": {"title": "Open Karaoke Studio", "version": "1"},
        "paths": {},
        "components": {
            "schemas": {name: _trimmed(models[name]) for name in sorted(models)}
        },
    }


def render_schema() -> str:
    return json.dumps(build_schema(), indent=2, ensure_ascii=False) + "\n"


if __name__ == "__main__":
    SCHEMA_FILE.write_text(render_schema(), encoding="utf-8")
    print(f"Wrote {SCHEMA_FILE}")
