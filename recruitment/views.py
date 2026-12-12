import csv

from django.db.models import Count
from django.http import HttpResponse
from rest_framework import permissions, viewsets
from rest_framework.views import APIView

from accounts.models import User

from .models import Application, Candidate, JobOpening, RecruitmentInterview
from .serializers import ApplicationSerializer, CandidateSerializer, JobOpeningSerializer, RecruitmentInterviewSerializer


class IsHR(permissions.BasePermission):
    def has_permission(self, request, view):
        return request.user.is_authenticated and request.user.role == User.Role.HR


class JobOpeningViewSet(viewsets.ModelViewSet):
    permission_classes = (IsHR,)
    serializer_class = JobOpeningSerializer
    queryset = JobOpening.objects.annotate(application_count=Count("applications"))

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)


class CandidateViewSet(viewsets.ModelViewSet):
    permission_classes = (IsHR,)
    serializer_class = CandidateSerializer
    queryset = Candidate.objects.annotate(application_count=Count("applications"))


class ApplicationViewSet(viewsets.ModelViewSet):
    permission_classes = (IsHR,)
    serializer_class = ApplicationSerializer
    queryset = Application.objects.select_related("candidate", "job", "interview")


class RecruitmentInterviewViewSet(viewsets.ModelViewSet):
    permission_classes = (IsHR,)
    serializer_class = RecruitmentInterviewSerializer
    queryset = RecruitmentInterview.objects.select_related("application__candidate", "application__job")


class RecruitmentExportView(APIView):
    permission_classes = (IsHR,)

    def get(self, request):
        export_type = request.query_params.get("type", "applications")
        response = HttpResponse(content_type="text/csv")
        response["Content-Disposition"] = f'attachment; filename="recruitment-{export_type}.csv"'
        writer = csv.writer(response)
        if export_type == "jobs":
            writer.writerow(["Title", "Department", "Status", "Experience", "Applications"])
            for job in JobOpening.objects.annotate(application_count=Count("applications")):
                writer.writerow([job.title, job.department, job.get_status_display(), job.experience_level, job.application_count])
        elif export_type == "candidates":
            writer.writerow(["Name", "Email", "Phone", "Experience years", "Skills"])
            for candidate in Candidate.objects.all():
                writer.writerow([candidate.full_name, candidate.email, candidate.phone, candidate.experience_years, ", ".join(candidate.skills)])
        else:
            writer.writerow(["Candidate", "Email", "Job", "Stage", "Match score", "Interview status"])
            for application in Application.objects.select_related("candidate", "job", "interview"):
                interview = getattr(application, "interview", None)
                writer.writerow([application.candidate.full_name, application.candidate.email, application.job.title, application.get_stage_display(), application.match_score, interview.get_status_display() if interview else "Not scheduled"])
        return response
