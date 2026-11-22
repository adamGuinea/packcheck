import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# The tools and eval scripts are run as scripts, not installed packages.
for folder in ("tools", "tools/synthpack", "eval"):
    sys.path.insert(0, str(ROOT / folder))
