from rest_framework.routers import DefaultRouter
from django.urls import path

from .views import ApplicationViewSet, CandidateApplicationsView, CandidateJobsView, CandidateViewSet, JobOpeningViewSet, RecruitmentExportView, RecruitmentInterviewViewSet


router = DefaultRouter()
router.register("jobs", JobOpeningViewSet, basename="job")
router.register("candidates", CandidateViewSet, basename="candidate")
router.register("applications", ApplicationViewSet, basename="application")
router.register("interviews", RecruitmentInterviewViewSet, basename="recruitment-interview")

urlpatterns = [path("export/", RecruitmentExportView.as_view(), name="recruitment-export"), path("candidate/jobs/", CandidateJobsView.as_view(), name="candidate-jobs"), path("candidate/applications/", CandidateApplicationsView.as_view(), name="candidate-applications"), *router.urls]
