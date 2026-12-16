from django.core.management.base import BaseCommand
from django.utils import timezone

from privacy.models import AccountDeletionRequest, DataSubjectRequest, Notification
from privacy.services import deliver


class Command(BaseCommand):
    help = "Report overdue privacy work and optionally retry pending safe email delivery"

    def add_arguments(self, parser):
        parser.add_argument("--deliver", action="store_true")

    def handle(self, *args, **options):
        now = timezone.now()
        self.stdout.write(
            f"overdue_subject_requests={DataSubjectRequest.objects.filter(status='pending', due_at__lt=now).count()}"
        )
        self.stdout.write(
            f"overdue_deletions={AccountDeletionRequest.objects.filter(completed_at__isnull=True, due_at__lt=now).count()}"
        )
        if options["deliver"]:
            for pk in (
                Notification.objects.filter(email_requested=True, email_delivered_at__isnull=True)
                .values_list("pk", flat=True)
                .iterator()
            ):
                deliver(pk)
