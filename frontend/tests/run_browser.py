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
        seed = "from accounts.models import CustomUser,UserRole,CoachProfile,ParentProfile; from django.utils import timezone\nfor name,roles in [('coach',['coach']),('parent',['parent']),('dual',['coach','parent']),('reset',['coach']),('delete',['coach']),('profile',['coach']),('team-create',['coach']),('teams',['coach']),('teams-other',['coach']),('assistant',['coach']),('paging',['coach']),('handover-owner',['coach']),('handover-recipient',['coach']),('handover-stranger',['coach'])]:\n u=CustomUser.objects.create_user(email=name+'@example.test',password='Synthetic-Only-583!',first_name='Test',last_name='User',status='active',email_verified_at=timezone.now())\n for role in roles:\n  UserRole.objects.create(user=u,role=role)\n  (CoachProfile if role=='coach' else ParentProfile).objects.create(user=u)\n"
        seed += """
from teams.services import create_team, invite, resolve_invitation
from tests.test_fe03 import child
from parent_access.models import PlayerAccessRequest
from datetime import timedelta
owner=CustomUser.objects.get(email='teams@example.test')
assistant=CustomUser.objects.get(email='assistant@example.test')
a=create_team(owner,{'name':'Alpha synthetic','birth_year':2014})
b=create_team(owner,{'name':'Beta synthetic','birth_year':2015})
for i in range(30): child(a,owner,f'Alpha {i:02}')
for i in range(2): child(b,owner,f'Beta {i:02}')
resolve_invitation(invite(a.pk,owner,assistant.email).pk,assistant,'accept')
create_team(assistant,{'name':'Assistant own team','birth_year':2015})
foreign=CustomUser.objects.get(email='teams-other@example.test')
create_team(foreign,{'name':'Foreign private team','birth_year':2013})
paging=CustomUser.objects.get(email='paging@example.test')
for i in range(25): create_team(paging,{'name':f'Page {i:02}','birth_year':2014})
handover=CustomUser.objects.get(email='handover-owner@example.test')
recipient=CustomUser.objects.get(email='handover-recipient@example.test')
live=create_team(handover,{'name':'FE04 live'})
child(live,handover,'Handover child')
create_team(handover,{'name':'FE04 cancel'})
expired_team=create_team(handover,{'name':'FE04 expired'})
expired=invite(expired_team.pk,handover,recipient.email)
expired.expires_at=timezone.now()-timedelta(seconds=1)
expired.save(update_fields=['expires_at'])
PlayerAccessRequest.objects.create(parent=CustomUser.objects.get(email='parent@example.test'),target_coach=owner,expires_at=timezone.now()+timedelta(days=1))
"""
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
