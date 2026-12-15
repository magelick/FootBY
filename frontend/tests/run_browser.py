"""Run the production browser shell against real Django and isolated PostgreSQL."""

import json
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import psycopg


def main():
    report = Path(sys.argv[1])
    root = Path.cwd().parent
    env = os.environ.copy()
    name = "footby_fe01_browser"
    env.update(
        CI="1",
        FOOTBY_SECRET_KEY="synthetic-browser-only",
        FOOTBY_DB_PASSWORD="footby_krok_synthetic_only",
        FOOTBY_DB_HOST="127.0.0.1",
        FOOTBY_DB_PORT="55433",
        FOOTBY_DB_NAME=name,
        FOOTBY_DB_USER="footby",
        FOOTBY_API_ORIGIN="http://127.0.0.1:8010",
    )
    connect = {
        "host": "127.0.0.1",
        "port": 55433,
        "dbname": "footby",
        "user": "footby",
        "password": env["FOOTBY_DB_PASSWORD"],
    }
    mailbox = report.parent / (report.stem + "-mail")
    mailbox.mkdir(exist_ok=True)
    env.update(
        FOOTBY_EMAIL_BACKEND="django.core.mail.backends.filebased.EmailBackend",
        FOOTBY_EMAIL_FILE_PATH=str(mailbox),
        FOOTBY_FRONTEND_BASE_URL="http://127.0.0.1:4173",
        FOOTBY_PRIVATE_MEDIA_ROOT=str(report.parent / (report.stem + "-media")),
        FOOTBY_PRIVACY_DOMAIN="accounts.privacy_domain.AccountDomain",
        FOOTBY_PRIVACY_POLICY=json.dumps(
            {"version": "synthetic-fe02-browser-only", "request_days": 7}
        ),
    )
    server = None
    with psycopg.connect(**connect, autocommit=True) as db:
        db.execute("DROP DATABASE IF EXISTS " + name)
        db.execute("CREATE DATABASE " + name)
    try:
        subprocess.run(
            [sys.executable, "backend/manage.py", "migrate", "--noinput"],
            cwd=root,
            env=env,
            check=True,
        )
        seed = "from accounts.models import CustomUser,UserRole,CoachProfile,ParentProfile; from django.utils import timezone\nfor name,roles in [('coach',['coach']),('parent',['parent']),('dual',['coach','parent']),('reset',['coach']),('delete',['coach']),('profile',['coach'])]:\n u=CustomUser.objects.create_user(email=name+'@example.test',password='Synthetic-Only-583!',first_name='Test',last_name='User',status='active',email_verified_at=timezone.now())\n for role in roles:\n  UserRole.objects.create(user=u,role=role)\n  (CoachProfile if role=='coach' else ParentProfile).objects.create(user=u)\n"
        subprocess.run(
            [sys.executable, "backend/manage.py", "shell", "-c", seed],
            cwd=root,
            env=env,
            check=True,
        )
        with open(report.with_suffix(".server.log"), "w") as log:
            server = subprocess.Popen(
                [
                    sys.executable,
                    "backend/manage.py",
                    "runserver",
                    "127.0.0.1:8010",
                    "--noreload",
                ],
                cwd=root,
                env=env,
                stdout=log,
                stderr=log,
            )
            for _ in range(100):
                try:
                    urllib.request.urlopen(
                        "http://127.0.0.1:8010/api/v1/auth/csrf", timeout=1
                    )
                    break
                except OSError:
                    time.sleep(0.1)
            else:
                raise RuntimeError("Django did not start")
            subprocess.run(
                [
                    "node",
                    "node_modules/@playwright/test/cli.js",
                    "test",
                    "--output=" + str(report.parent / (report.stem + "-browser")),
                ],
                env=env,
                check=True,
            )
        report.write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "observations": {
                        "browser_suite_passed": True,
                        "real_backend": True,
                    },
                }
            )
        )
    finally:
        if server:
            server.terminate()
            server.wait(timeout=10)
        with psycopg.connect(**connect, autocommit=True) as db:
            db.execute("DROP DATABASE IF EXISTS " + name)


if __name__ == "__main__":
    main()
