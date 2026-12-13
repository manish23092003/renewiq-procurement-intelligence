"""Central configuration and security allowlists for the RenewIQ backend."""
from __future__ import annotations

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import pipeline_runner  # noqa: E402

APP_NAME = "RenewIQ Procurement Intelligence API"
APP_VERSION = "0.3.0"
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8000

# Strictly allowlisted dataset presets resolved relative to PROJECT_ROOT.
# Clients may only pass dataset keys from this mapping; arbitrary paths are rejected.
ALLOWED_DATASETS: dict[str, Path] = dict(pipeline_runner.DATASET_PATHS)
DATASET_SIZE_LABELS: dict[str, str] = dict(pipeline_runner.DATASET_SIZES)

# Localhost-only CORS allowlist for local frontend development.
CORS_ALLOW_ORIGINS: list[str] = [
    "http://localhost:3000",
    "http://127.0.0.1:3000",
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "http://localhost:4173",
    "http://127.0.0.1:4173",
    "http://localhost:8000",
    "http://127.0.0.1:8000",
]

# Explicit access boundary for the local hackathon demo administrative aggregate.
# Ordinary user endpoints (/api/summary) never fall back to admin scope.
ADMIN_DEMO_SCOPE_HEADER = "X-RenewIQ-Admin-Scope"
ADMIN_DEMO_SCOPE_VALUE = "local-demo-operator"
ALLOWED_ADMIN_CLIENT_HOSTS: frozenset[str] = frozenset(
    {"127.0.0.1", "::1", "localhost", "testclient"}
)
