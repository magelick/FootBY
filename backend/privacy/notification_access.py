"""Notification visibility and targets use current authority, never stored payload."""

from rest_framework.exceptions import PermissionDenied

LIFECYCLES = {"playeraccessrequest", "playerinvitation", "coachinvitation", "ownershiptransfer", "access_lifecycle"}


def verified(user):
    return bool(user.is_active and user.status == "active" and user.email_verified_at)


def service_visible(user, resource_type, resource_id):
    """Generic own lifecycle receipts may be delivered after a viewing role ends."""
    from parent_access.models import ParentPlayer, PlayerAccessRequest, PlayerInvitation
    from teams.models import CoachInvitation, OwnershipTransfer

    if not verified(user):
        return False
    if resource_type == "access_lifecycle":
        return ParentPlayer.objects.filter(pk=resource_id, parent=user).exists()
    if resource_type == "playeraccessrequest":
        row = PlayerAccessRequest.objects.filter(pk=resource_id).first()
        return bool(row and user.pk in (row.parent_id, row.target_coach_id))
    if resource_type == "playerinvitation":
        row = PlayerInvitation.objects.filter(pk=resource_id).first()
        return bool(row and (row.parent_id == user.pk or resolve(user, resource_type, resource_id, "coach")))
    if resource_type == "coachinvitation":
        row = CoachInvitation.objects.filter(pk=resource_id).first()
        return bool(
            row and (row.email.lower() == user.email.lower() or resolve(user, resource_type, resource_id, "coach"))
        )
    if resource_type == "ownershiptransfer":
        row = OwnershipTransfer.objects.filter(pk=resource_id).first()
        return bool(row and (row.recipient_id == user.pk or resolve(user, resource_type, resource_id, "coach")))
    return False


def resolve(user, resource_type, resource_id, role):
    from assessments.models import Assessment
    from core.access import resource_current
    from parent_access.frontend import primary
    from parent_access.models import ParentPlayer, PlayerAccessRequest, PlayerInvitation
    from parent_access.services import account, require_access
    from players.api import coach_access, parent_membership, visible_membership
    from teams.models import CoachInvitation, OwnershipTransfer, TeamCoach

    if role not in {"coach", "parent"}:
        return None
    try:
        account(user, role)
        if resource_type == "access_lifecycle":
            return (
                "/parent/access"
                if role == "parent" and ParentPlayer.objects.filter(pk=resource_id, parent=user).exists()
                else None
            )
        if resource_type == "playeraccessrequest":
            row = PlayerAccessRequest.objects.filter(pk=resource_id).first()
            if row and (
                (role == "parent" and row.parent_id == user.pk) or (role == "coach" and row.target_coach_id == user.pk)
            ):
                return f"/{role}/access"
        elif resource_type == "playerinvitation":
            row = PlayerInvitation.objects.select_related("evidence").filter(pk=resource_id).first()
            if row:
                if role == "parent" and row.parent_id == user.pk:
                    return f"/parent/invitations/players/{row.pk}"
                if role == "coach":
                    primary(user, row.evidence.team_id, row.evidence.player_id)
                    return f"/coach/teams/{row.evidence.team_id}/players/{row.evidence.player_id}/access"
        elif resource_type in {"coachinvitation", "ownershiptransfer"} and role == "coach":
            model = CoachInvitation if resource_type == "coachinvitation" else OwnershipTransfer
            row = model.objects.filter(pk=resource_id).first()
            if row:
                recipient = (
                    row.email.lower() == user.email.lower() if model is CoachInvitation else row.recipient_id == user.pk
                )
                member = TeamCoach.objects.filter(
                    team_id=row.team_id, coach=user, status="active", left_at__isnull=True
                )
                if (
                    recipient
                    or (row.created_by_id == user.pk and member.exists())
                    or member.filter(role="primary").exists()
                ):
                    path = "invitations" if model is CoachInvitation else "transfers"
                    return f"/coach/{path}/{row.pk}"
        elif resource_type == "assessment":
            row = Assessment.objects.filter(pk=resource_id).first()
            if row and resource_current(row.team_id, row.player_id, "assessment"):
                if role == "parent" and row.status == "published":
                    require_access(user, row.team_id, row.player_id, "assessments")
                    return f"/parent/children/{row.player_id}/assessments/{row.pk}?team_id={row.team_id}"
                if role == "coach" and coach_access(user, row.team_id):
                    return f"/coach/teams/{row.team_id}/players/{row.player_id}/assessments/{row.pk}"
        elif resource_type == "player":
            row = parent_membership(user, resource_id) if role == "parent" else visible_membership(user, resource_id)
            if row:
                return (
                    f"/parent/children/{resource_id}?team_id={row.team_id}"
                    if role == "parent"
                    else f"/coach/teams/{row.team_id}/players/{resource_id}"
                )
        elif resource_type == "parentplayer" and role == "parent":
            row = ParentPlayer.objects.filter(pk=resource_id, parent=user).first()
            if row and require_access(user, row.team_id, row.player_id).pk == row.pk:
                return f"/parent/children/{row.player_id}?team_id={row.team_id}"
        elif resource_type == "team" and role == "coach" and coach_access(user, resource_id):
            return f"/coach/teams/{resource_id}"
    except PermissionDenied:
        return None
    return None
