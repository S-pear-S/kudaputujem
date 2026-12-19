"""`apps/web/lib/api-types.ts` mora da odgovara šemi koju API stvarno daje.

Šema dolazi iz `app.openapi()`, bez pokretanja servera. Poredi sam generator (`--check`), pa
ovde nema druge kopije pravila. Kad test padne: `npm run types` u apps/web (README tamo).
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

_WEB = Path(__file__).resolve().parents[2] / "web"
_GENERATOR = _WEB / "node_modules" / "openapi-typescript" / "bin" / "cli.js"
_NODE = shutil.which("node")


@pytest.mark.skipif(
    _NODE is None or not _GENERATOR.exists(), reason="nema node ili npm install u apps/web"
)
def test_generated_types_match_openapi(tmp_path: Path) -> None:
    from travelapi.app import app

    schema = tmp_path / "openapi.json"
    schema.write_text(json.dumps(app.openapi()), encoding="utf-8")
    assert _NODE is not None
    result = subprocess.run(
        [_NODE, str(_GENERATOR), str(schema), "-o", "lib/api-types.ts", "--check"],
        cwd=_WEB,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert result.returncode == 0, (
        f"lib/api-types.ts je zastareo, pokrenuti `npm run types`:\n{result.stdout}{result.stderr}"
    )
