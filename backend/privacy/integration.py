"""BE02-05 adapter contract. Implement using locked domain rows in the same DB.

Deletion must end memberships, accept only already confirmed successors, restrict
ownerless teams and create finite retention reviews. Finalization must apply the
approved retention/erasure procedure to children, assessments and media, preserving
other lawful relationships. Never infer ownership from request fields.
"""

from django.conf import settings
from django.utils.module_loading import import_string


class ClosedDomain:
    def can_represent(self, user, subject_id):
        return user.is_active and user.id == subject_id

    def can_view(self, user, resource_type, resource_id):
        return False

    def authority_current(self, consent):
        return False

    def account_impact(self, user):
        return {"ready": False, "teams": [], "blocker": "BE02-05 adapter required"}

    def suspend_account(self, user):
        return False

    def finalize_account(self, user, policy_version):
        return False

    def processing_changed(self, subject_id, scope_id, purpose, allowed):
        # Every domain read/write/media/delivery must also call processing_allowed.
        pass


def domain():
    return import_string(getattr(settings, "FOOTBY_PRIVACY_DOMAIN", "privacy.integration.ClosedDomain"))()
