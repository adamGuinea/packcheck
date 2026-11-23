import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# The repo root, for the ingestion package; tools and eval scripts are run as scripts.
sys.path.insert(0, str(ROOT))
for folder in ("tools", "tools/synthpack", "eval"):
    sys.path.insert(0, str(ROOT / folder))
