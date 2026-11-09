"""Print the actual application OpenAPI schema as JSON."""

import json

from app.api.main import app

print(json.dumps(app.openapi(), ensure_ascii=False, indent=2))
