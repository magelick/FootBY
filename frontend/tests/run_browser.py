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
        FOOTBY_PYTHON=sys.executable,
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
            {"version": "synthetic-fe02-browser-only", "request_days": 7, "purposes": ["profile", "photo", "assessment"], "documents": ["synthetic-fe05-browser-only", "synthetic-fe08-v1"]}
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
        seed = "from accounts.models import CustomUser,UserRole,CoachProfile,ParentProfile; from django.utils import timezone\nfor name,roles in [('coach',['coach']),('parent',['parent']),('dual',['coach','parent']),('reset',['coach']),('delete',['coach']),('profile',['coach']),('team-create',['coach']),('teams',['coach']),('teams-other',['coach']),('assistant',['coach']),('paging',['coach']),('handover-owner',['coach']),('handover-recipient',['coach']),('handover-stranger',['coach']),('players',['coach']),('players-other',['coach']),('operator',['coach']),('assess-coach',['coach']),('assess-parent',['parent']),('access-coach',['coach']),('access-parent',['parent']),('access-invite',['parent']),('access-stranger',['parent']),('access-scope',['parent']),('privacy-coach',['coach']),('privacy-parent',['parent']),('privacy-dual',['coach','parent']),('privacy-legacy',['parent']),('privacy-history',['parent']),('notify-coach',['coach']),('notify-parent',['parent']),('notify-invite',['parent'])]:\n u=CustomUser.objects.create_user(email=name+'@example.test',password='Synthetic-Only-583!',first_name='Test',last_name='User',status='active',email_verified_at=timezone.now())\n for role in roles:\n  UserRole.objects.create(user=u,role=role)\n  (CoachProfile if role=='coach' else ParentProfile).objects.create(user=u)\n"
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
from tests.test_players import basis
from privacy.models import ProcessingBasis as PrivacyBasis
players_owner=CustomUser.objects.get(email='players@example.test')
operator=CustomUser.objects.get(email='operator@example.test')
operator.is_staff=True
operator.is_superuser=True
operator.save()
empty=create_team(players_owner,{'name':'FE05 empty'})
ready=create_team(players_owner,{'name':'FE05 ready'})
basis(ready,operator,'profile')
race=create_team(players_owner,{'name':'FE05 race'})
race_assistant=CustomUser.objects.get(email='players-other@example.test')
resolve_invitation(invite(race.pk,players_owner,race_assistant.email).pk,race_assistant,'accept')
basis(race,operator,'profile')
photo_team=create_team(players_owner,{'name':'FE05 photo'})
photo_child=child(photo_team,players_owner,'Photo child')
basis(photo_team,operator,'photo',photo_child)
revoke_team=create_team(players_owner,{'name':'FE05 revoke'})
revoke_child=child(revoke_team,players_owner,'Revoke child')
basis(revoke_team,operator,'photo',revoke_child)
PrivacyBasis.objects.create(subject_id=revoke_child.pk,scope_id=revoke_team.pk,purpose='profile',kind='other',document_version='synthetic-fe05-browser-only',reference='synthetic-operator-only',recorded_by=operator,valid_until=timezone.now()+timedelta(days=1),review_at=timezone.now()+timedelta(days=1))
from tests.test_fe06 import approved_method, input_data
from assessments import services as assessment_services
from parent_access.models import AccessEvidence
from parent_access.services import grant_access
assess_coach=CustomUser.objects.get(email='assess-coach@example.test')
assess_parent=CustomUser.objects.get(email='assess-parent@example.test')
assess_team=create_team(assess_coach,{'name':'FE06 team'})
assess_player=child(assess_team,assess_coach,'Assessment child')
basis(assess_team,operator,'assessment',assess_player)
version1,protocols1=approved_method(operator,'Synthetic FE06 1')
version2,protocols2=approved_method(operator,'Synthetic FE06 2')
def allow_assessments(player):
 e=AccessEvidence.objects.create(parent=assess_parent,team_id=assess_team.pk,player_id=player.pk,verification='synthetic-fe06-proof',basis='synthetic-fe06-only',scope=['profile','assessments'],verified_by=operator,expires_at=timezone.now()+timedelta(days=1))
 grant_access(assess_coach,assess_parent,e)
allow_assessments(assess_player)
private_player=child(assess_team,assess_coach,'Private other child')
basis(assess_team,operator,'assessment',private_player)
revoked_player=child(assess_team,assess_coach,'Assessment revoke')
basis(assess_team,operator,'assessment',revoked_player)
allow_assessments(revoked_player)
revoked_data=input_data(str(assess_team.pk),version1,protocols1)
from datetime import date
revoked_data['tested_on']=date(2026,6,14)
assessment_services.publish(assessment_services.create(assess_coach,revoked_player.pk,revoked_data).pk,assess_coach)
conflict_player=child(assess_team,assess_coach,'Assessment conflict')
basis(assess_team,operator,'assessment',conflict_player)
no_method_player=child(assess_team,assess_coach,'No method age')
no_method_player.birth_date=date(2000,1,1)
no_method_player.save()
basis(assess_team,operator,'assessment',no_method_player)
from parent_access.models import CoachDirectory
access_coach=CustomUser.objects.get(email='access-coach@example.test')
access_coach.first_name='Access'
access_coach.last_name='Coach'
access_coach.save()
CoachDirectory.objects.create(coach=access_coach,listed=True,approved_by=operator)
access_team=create_team(access_coach,{'name':'FE07 team'})
access_child=child(access_team,access_coach,'Access child')
basis(access_team,operator,'photo',access_child)
from players.api import PhotoUploadView
from rest_framework.test import APIClient
from tests.test_players import image_upload
uploader=APIClient()
uploader.force_authenticate(access_coach)
uploader.post(f'/api/v1/players/{access_child.pk}/photo',{'file':image_upload()},format='multipart')
child(access_team,access_coach,'Hidden other child')
basis(access_team,operator,'assessment',access_child)
access_assessment_data=input_data(str(access_team.pk),version1,protocols1)
access_assessment_data['tested_on']=date(2026,6,14)
assessment_services.publish(assessment_services.create(access_coach,access_child.pk,access_assessment_data).pk,access_coach)
AccessEvidence.objects.create(parent=CustomUser.objects.get(email='access-scope@example.test'),team_id=access_team.pk,player_id=access_child.pk,verification='synthetic-fe07-partial-proof',basis='synthetic-fe07-only',scope=['assessments'],verified_by=operator,expires_at=timezone.now()+timedelta(days=1))
for email in ['access-parent@example.test','access-invite@example.test']:
 AccessEvidence.objects.create(parent=CustomUser.objects.get(email=email),team_id=access_team.pk,player_id=access_child.pk,verification='synthetic-fe07-proof',basis='synthetic-fe07-only',scope=['profile','media'],verified_by=operator,expires_at=timezone.now()+timedelta(days=1))
privacy_coach=CustomUser.objects.get(email='privacy-coach@example.test')
privacy_parent=CustomUser.objects.get(email='privacy-parent@example.test')
privacy_dual=CustomUser.objects.get(email='privacy-dual@example.test')
CoachProfile.objects.filter(user=privacy_dual).update(contact='Synthetic coach contact',education='Synthetic coach education')
ParentProfile.objects.filter(user=privacy_dual).update(contact='Synthetic parent contact')
CoachDirectory.objects.create(coach=privacy_dual,listed=True,approved_by=operator)
privacy_team=create_team(privacy_coach,{'name':'FE08 team'})
privacy_first=child(privacy_team,privacy_coach,'Privacy first')
privacy_second=child(privacy_team,privacy_coach,'Privacy second')
privacy_third=child(privacy_team,privacy_coach,'Privacy foreign')
photo_basis=basis(privacy_team,operator,'photo',privacy_first)
basis(privacy_team,operator,'assessment',privacy_first)
uploader.force_authenticate(privacy_coach)
uploader.post(f'/api/v1/players/{privacy_first.pk}/photo',{'file':image_upload()},format='multipart')
PrivacyBasis.objects.create(subject_id=privacy_first.pk,scope_id=privacy_team.pk,purpose='photo',kind='other',document_version='synthetic-fe08-v1',reference='synthetic-historical-withdrawal',recorded_by=operator,valid_until=timezone.now()+timedelta(days=1),review_at=timezone.now()+timedelta(days=1),revoked_at=timezone.now())
for index,p in enumerate([privacy_first,privacy_second]):
 e=AccessEvidence.objects.create(parent=privacy_parent,team_id=privacy_team.pk,player_id=p.pk,verification=f'synthetic-privacy-proof-{index}',basis='synthetic-fe08-only',scope=['profile','assessments','media'] if index==0 else ['profile'],verified_by=operator,expires_at=timezone.now()+timedelta(days=1))
 grant_access(privacy_coach,privacy_parent,e)
privacy_data=input_data(str(privacy_team.pk),version1,protocols1)
privacy_data['tested_on']=date(2026,6,14)
assessment_services.publish(assessment_services.create(privacy_coach,privacy_first.pk,privacy_data).pk,privacy_coach)
from tests.test_fe08 import document
privacy_doc=document({'admin':operator})
from players.models import RepresentativeVerification, Consent as PlayerConsent, ProcessingBasis as PlayerBasis
legacy_parent=CustomUser.objects.get(email='privacy-legacy@example.test')
legacy_team=create_team(privacy_coach,{'name':'FE08 legacy'})
legacy_child=child(legacy_team,privacy_coach,'Legacy child')
legacy_verification=RepresentativeVerification.objects.create(representative=legacy_parent,status='verified',verified_at=timezone.now(),expires_at=timezone.now()+timedelta(days=1),evidence_reference='synthetic-legacy-verification')
legacy_consent=PlayerConsent.objects.create(purpose='photo',document_version='legacy-synthetic-v1',granted_by=legacy_parent,verification=legacy_verification,granted_at=timezone.now(),evidence_reference='synthetic-legacy-consent')
PlayerBasis.objects.create(team=legacy_team,player=legacy_child,purpose='photo',basis_type='consent',document_version=legacy_consent.document_version,approved_by=operator,consent=legacy_consent,evidence_reference='synthetic-legacy-approval',valid_from=timezone.now())
uploader.force_authenticate(privacy_coach)
uploader.post(f'/api/v1/players/{legacy_child.pk}/photo',{'file':image_upload()},format='multipart')
legacy_evidence=AccessEvidence.objects.create(parent=legacy_parent,team_id=legacy_team.pk,player_id=legacy_child.pk,verification='synthetic-legacy-current-operator',basis='synthetic-legacy-only',scope=['profile','media'],verified_by=operator,expires_at=timezone.now()+timedelta(days=1))
grant_access(privacy_coach,legacy_parent,legacy_evidence)
history_parent=CustomUser.objects.get(email='privacy-history@example.test')
history_team=create_team(privacy_coach,{'name':'FE08 archived'})
history_child=child(history_team,privacy_coach,'Archived private child')
history_evidence=AccessEvidence.objects.create(parent=history_parent,team_id=history_team.pk,player_id=history_child.pk,verification='synthetic-history-proof',basis='synthetic-history-only',scope=['profile'],verified_by=operator,expires_at=timezone.now()+timedelta(days=1))
grant_access(privacy_coach,history_parent,history_evidence)
from privacy.services import grant_consent
from teams.services import archive_team
grant_consent(operator,dict(representative=history_parent,subject_id=history_child.pk,scope_id=history_team.pk,purpose='photo',document_version=privacy_doc.version,authority_reference=history_evidence.verification,review_at=privacy_doc.review_at))
archive_team(history_team.pk,privacy_coach,'Synthetic archival only')

notify_coach=CustomUser.objects.get(email='notify-coach@example.test')
notify_coach.first_name='Notify'
notify_coach.last_name='Coach'
notify_coach.save()
notify_parent=CustomUser.objects.get(email='notify-parent@example.test')
notify_parent.first_name='Notify'
notify_parent.last_name='Parent'
notify_parent.save()
CoachDirectory.objects.create(coach=notify_coach,listed=True,approved_by=operator)
notify_team=create_team(notify_coach,{'name':'FE09 team'})
notify_child=child(notify_team,notify_coach,'Notify child')
basis(notify_team,operator,'photo',notify_child)
basis(notify_team,operator,'assessment',notify_child)
uploader.force_authenticate(notify_coach)
uploader.post(f'/api/v1/players/{notify_child.pk}/photo',{'file':image_upload()},format='multipart')
for recipient in [notify_parent,CustomUser.objects.get(email='notify-invite@example.test')]:
 AccessEvidence.objects.create(parent=recipient,team_id=notify_team.pk,player_id=notify_child.pk,verification='synthetic-fe09-proof',basis='synthetic-fe09-only',scope=['profile','assessments','media'],verified_by=operator,expires_at=timezone.now()+timedelta(days=1))
notify_data=input_data(str(notify_team.pk),version1,protocols1)
notify_data['tested_on']=date(2026,6,14)
assessment_services.create(notify_coach,notify_child.pk,notify_data)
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
