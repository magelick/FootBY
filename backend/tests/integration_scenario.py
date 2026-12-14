"""KROK scenario: run the complete backend suite against an isolated PostgreSQL."""

import json
import os
import subprocess
import sys
from pathlib import Path

import psycopg


def main():
    report = Path(sys.argv[1])
    env = os.environ.copy()
    env.update(
        {
            "FOOTBY_DB_PASSWORD": "footby_krok_synthetic_only",
            "FOOTBY_DB_HOST": "127.0.0.1",
            "FOOTBY_DB_PORT": "55433",
            "FOOTBY_DB_NAME": "footby",
            "FOOTBY_DB_USER": "footby",
        }
    )
    with psycopg.connect(
        host="127.0.0.1", port=55433, dbname="footby", user="footby", password=env["FOOTBY_DB_PASSWORD"]
    ) as connection:
        assert connection.info.server_version >= 170000
    result = subprocess.run([sys.executable, "-m", "pytest", "backend", "-q"], env=env, check=False)
    if result.returncode:
        return result.returncode
    report.write_text(
        json.dumps({"schema_version": 1, "observations": {"postgresql_version": 17, "suite_passed": True}})
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
