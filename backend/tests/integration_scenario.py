"""KROK scenario: run the complete backend suite against an isolated PostgreSQL."""

import json
import os
import subprocess
import sys
import xml.etree.ElementTree as ET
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
    junit = report.with_suffix(".junit.xml")
    result = subprocess.run(
        [sys.executable, "-m", "pytest", "backend", "-q", "--junitxml=" + str(junit)], env=env, check=False
    )
    if result.returncode:
        return result.returncode
    cases = list(ET.parse(junit).getroot().iter("testcase"))
    concurrency = [
        case
        for case in cases
        if case.attrib.get("name")
        == "test_fe02_postgres_concurrent_leave_and_account_deletion_returns_retry_without_deadlock"
    ]
    assert len(concurrency) == 1 and not list(concurrency[0])
    notification_cases = [
        case
        for case in cases
        if case.attrib.get("name")
        in {
            "test_fe09_notification_rollback_retry_concurrent_delivery",
            "test_fe09_account_cleanup_does_not_wait_for_busy_parent_notification_recipient",
        }
    ]
    assert len(notification_cases) == 2 and all(not list(case) for case in notification_cases)
    report.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "observations": {
                    "postgresql_version": 17,
                    "suite_passed": True,
                    "account_concurrency_passed": True,
                    "notification_concurrency_passed": True,
                },
            }
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
