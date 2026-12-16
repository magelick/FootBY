from django.urls import path

from . import frontend, notifications, views

urlpatterns = [
    path("notifications/unread", notifications.Unread.as_view()),
    path("notifications/read-all", notifications.ReadAll.as_view()),
    path("notifications/<uuid:pk>/open", notifications.OpenNotification.as_view()),
    path("me/player-consents/<uuid:consent_id>/revoke", frontend.LegacyConsentRevoke.as_view()),
    path("parent/privacy-contexts", frontend.PrivacySubjects.as_view()),
    path("parent/privacy-contexts/<uuid:evidence_id>", frontend.PrivacyContext.as_view()),
    path("privacy-documents/<uuid:document_id>", frontend.DocumentRead.as_view()),
    path("me/consents", frontend.RepresentativeConsent.as_view()),
    path("me/data-subject-requests", frontend.OwnSubjectRequests.as_view()),
    path("consents", views.ConsentList.as_view()),
    path("consents/<uuid:pk>/revoke", views.ConsentRevoke.as_view()),
    path("processing-bases", views.BasisList.as_view()),
    path("processing-bases/<uuid:pk>/revoke", views.BasisRevoke.as_view()),
    path("data-subject-requests", views.SubjectRequests.as_view()),
    path("data-subject-requests/<uuid:pk>", views.SubjectRequestDetail.as_view()),
    path("data-subject-requests/<uuid:pk>/resolve", views.ResolveRequest.as_view()),
    path("me/deletion-request", views.DeleteAccount.as_view()),
    path("account-deletion-requests", views.Deletions.as_view()),
    path("account-deletion-requests/<uuid:pk>/finalize", views.FinalizeDeletion.as_view()),
    path("account-deletion-requests/<uuid:pk>/reconcile", views.ReconcileDeletion.as_view()),
    path("audit-logs", views.AuditList.as_view()),
    path("notifications", views.NotificationList.as_view()),
    path("notifications/<uuid:pk>/read", views.NotificationRead.as_view()),
]
