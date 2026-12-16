from django.urls import path

from . import api

urlpatterns = [
    path("parent/players/<uuid:player_id>/assessments", api.ParentAssessmentList.as_view()),
    path("parent/players/<uuid:player_id>/progress", api.ParentProgress.as_view()),
    path("parent/assessments/<uuid:pk>", api.ParentAssessmentDetail.as_view()),
    path("methodologies", api.Methodologies.as_view()),
    path("players/<uuid:player_id>/assessments", api.AssessmentList.as_view()),
    path("players/<uuid:player_id>/progress", api.Progress.as_view()),
    path("assessments/<uuid:pk>", api.AssessmentDetail.as_view()),
    path("assessments/<uuid:pk>/publish", api.Publish.as_view()),
    path("assessments/<uuid:pk>/correct", api.Correct.as_view()),
]
