"""KROK adapter: propagate browser test failures and publish a fresh report."""

import json
import subprocess
import sys
from pathlib import Path

result = subprocess.run(["./node_modules/.bin/playwright", "test"], check=False)
if result.returncode:
    raise SystemExit(result.returncode)
Path(sys.argv[1]).write_text(json.dumps({"schema_version": 1, "observations": {"browser_passed": True}}))
