from django.urls import path

from . import api

urlpatterns = [
    path("methodologies", api.Methodologies.as_view()),
    path("players/<uuid:player_id>/assessments", api.AssessmentList.as_view()),
    path("players/<uuid:player_id>/progress", api.Progress.as_view()),
    path("assessments/<uuid:pk>", api.AssessmentDetail.as_view()),
    path("assessments/<uuid:pk>/publish", api.Publish.as_view()),
    path("assessments/<uuid:pk>/correct", api.Correct.as_view()),
]
