from datetime import timedelta

from django.db.models import Avg
from django.conf import settings
from django.contrib.auth.tokens import default_token_generator
from django.core.mail import send_mail
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode
from rest_framework import generics, permissions, status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from interviews.models import InterviewSession
from resumes.models import BuilderResume, ResumeAnalysis
from recruitment.models import Application, Candidate, JobOpening

from .models import Notification, User
from .serializers import EmployeeCreateSerializer, EmployeeStatusSerializer, EmployeeSummarySerializer, LoginSerializer, NotificationSerializer, PasswordResetConfirmSerializer, PasswordResetRequestSerializer, SignupSerializer, UserProfileSerializer


class IsHR(permissions.BasePermission):
    """Restrict organization-wide data and employee creation to HR users."""

    def has_permission(self, request, view):
        return request.user.is_authenticated and request.user.role == User.Role.HR


class SignupView(APIView):
    """Public endpoint used to create an employee or HR account."""

    permission_classes = [AllowAny]

    def post(self, request):
        serializer = SignupSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        return Response(
            {
                "message": "Account created successfully.",
                "user": {
                    "id": user.id,
                    "full_name": user.get_full_name() or user.username,
                    "email": user.email,
                    "role": user.role,
                },
            },
            status=status.HTTP_201_CREATED,
        )


class LoginView(APIView):
    """Public endpoint that returns JWT tokens after valid authentication."""

    permission_classes = [AllowAny]

    def post(self, request):
        serializer = LoginSerializer(
            data=request.data,
            context={"request": request},
        )
        serializer.is_valid(raise_exception=True)
        return Response(serializer.validated_data, status=status.HTTP_200_OK)


class PasswordResetRequestView(APIView):
    """Email a time-limited link without revealing registered addresses."""

    permission_classes = [AllowAny]

    def post(self, request):
        serializer = PasswordResetRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = User.objects.filter(email__iexact=serializer.validated_data["email"], is_active=True).first()
        if user:
            uid = urlsafe_base64_encode(force_bytes(user.pk))
            token = default_token_generator.make_token(user)
            reset_url = f"{settings.FRONTEND_URL.rstrip('/')}/reset-password?uid={uid}&token={token}"
            send_mail(
                "Reset your Resumind password",
                f"Hello {user.get_full_name() or user.username},\n\nReset your password using this secure link:\n{reset_url}\n\nIf you did not request this, ignore this email.",
                settings.DEFAULT_FROM_EMAIL,
                [user.email],
                fail_silently=False,
            )
        return Response({"message": "If an active account exists for that email, a reset link has been sent."})


class PasswordResetConfirmView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        serializer = PasswordResetConfirmSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response({"message": "Password reset successfully. You can now sign in."})


class ProfileView(APIView):
    """Return the profile associated with the authenticated JWT user."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        serializer = UserProfileSerializer(request.user)
        return Response(serializer.data, status=status.HTTP_200_OK)

    def patch(self, request):
        # Partial updates allow the Settings page to save only preference fields.
        serializer = UserProfileSerializer(request.user, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data, status=status.HTTP_200_OK)


class NotificationListView(APIView):
    """Return the current user's latest notifications and unread total."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        # User filtering prevents notifications from leaking between accounts.
        notifications = Notification.objects.filter(user=request.user)[:30]
        return Response({
            "unread_count": Notification.objects.filter(user=request.user, is_read=False).count(),
            "results": NotificationSerializer(notifications, many=True).data,
        })


class NotificationReadView(APIView):
    """Mark one user-owned notification as read."""

    permission_classes = [IsAuthenticated]

    def patch(self, request, pk):
        # Include the user in the lookup so IDs cannot access other accounts.
        notification = Notification.objects.filter(user=request.user, pk=pk).first()
        if notification is None:
            return Response({"detail": "Notification not found."}, status=status.HTTP_404_NOT_FOUND)
        notification.is_read = True
        notification.save(update_fields=["is_read"])
        return Response(NotificationSerializer(notification).data)


class NotificationReadAllView(APIView):
    """Mark every unread notification for the current user as read."""

    permission_classes = [IsAuthenticated]

    def post(self, request):
        Notification.objects.filter(user=request.user, is_read=False).update(is_read=True)
        return Response({"message": "All notifications marked as read."})


class HRDashboardView(APIView):
    """Return live organization metrics used by the HR dashboard."""

    permission_classes = [IsHR]

    def get(self, request):
        now = timezone.now()
        month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        week_start = now - timedelta(days=now.weekday())
        week_start = week_start.replace(hour=0, minute=0, second=0, microsecond=0)

        employees = User.objects.filter(role=User.Role.EMPLOYEE)
        employee_ids = employees.values_list("id", flat=True)
        analyses = ResumeAnalysis.objects.filter(user_id__in=employee_ids)
        completed_interviews = InterviewSession.objects.filter(
            user_id__in=employee_ids,
            status=InterviewSession.Status.COMPLETED,
        )
        total_employees = employees.count()
        active_employees = employees.filter(is_active=True).count()
        analyzed_employees = analyses.values("user_id").distinct().count()
        interviewed_employees = completed_interviews.values("user_id").distinct().count()
        average_score = analyses.aggregate(value=Avg("overall_score"))["value"]
        updated_resumes = BuilderResume.objects.filter(
            user_id__in=employee_ids,
            updated_at__gte=now - timedelta(days=7),
        ).count()

        def percentage(value):
            return round((value / total_employees) * 100) if total_employees else 0

        return Response({
            "total_employees": total_employees,
            "active_employees": active_employees,
            "resume_analyses": analyses.count(),
            "resume_analyses_this_month": analyses.filter(created_at__gte=month_start).count(),
            "interviews_completed": completed_interviews.count(),
            "interviews_completed_this_week": completed_interviews.filter(completed_at__gte=week_start).count(),
            "average_resume_score": round(average_score or 0),
            "resume_engagement_percent": percentage(analyzed_employees),
            "interview_engagement_percent": percentage(interviewed_employees),
            "active_employee_percent": percentage(active_employees),
            "updated_resumes_this_week": updated_resumes,
            "open_jobs": JobOpening.objects.filter(status=JobOpening.Status.PUBLISHED).count(),
            "total_candidates": Candidate.objects.count(),
            "shortlisted_candidates": Application.objects.filter(stage=Application.Stage.SHORTLISTED).count(),
            "selected_candidates": Application.objects.filter(stage=Application.Stage.SELECTED).count(),
        })


class HREmployeeListCreateView(generics.ListCreateAPIView):
    """Let HR users list employees and onboard a new employee account."""

    permission_classes = [IsHR]

    def get_queryset(self):
        return User.objects.filter(role=User.Role.EMPLOYEE).order_by("-date_joined")

    def get_serializer_class(self):
        return EmployeeCreateSerializer if self.request.method == "POST" else EmployeeSummarySerializer

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        employee = serializer.save()
        return Response(EmployeeSummarySerializer(employee).data, status=status.HTTP_201_CREATED)


class HREmployeeDetailView(APIView):
    """Return one employee's activity and allow HR to change account access."""

    permission_classes = [IsHR]

    def get_employee(self, pk):
        # Restrict the lookup to employee accounts so HR accounts can never be
        # modified through the employee-management endpoint.
        return get_object_or_404(User, pk=pk, role=User.Role.EMPLOYEE)

    def get(self, request, pk):
        employee = self.get_employee(pk)
        analyses = employee.resume_analyses.all()
        interviews = employee.interview_sessions.all()
        resumes = employee.builder_resumes.all()
        completed_interviews = interviews.filter(status=InterviewSession.Status.COMPLETED)
        average_resume_score = analyses.aggregate(value=Avg("overall_score"))["value"]
        average_interview_score = completed_interviews.aggregate(value=Avg("overall_score"))["value"]

        return Response({
            **EmployeeSummarySerializer(employee).data,
            "resume_count": resumes.count(),
            "analysis_count": analyses.count(),
            "interview_count": interviews.count(),
            "completed_interview_count": completed_interviews.count(),
            "average_resume_score": round(average_resume_score or 0),
            "average_interview_score": round(average_interview_score or 0),
            "skills": list(dict.fromkeys(
                skill.strip()
                for resume in resumes
                for skill in (resume.skill_items or [])
                if isinstance(skill, str) and skill.strip()
            ))[:20],
            "saved_resumes": [{
                "id": row.id,
                "title": row.title,
                "target_role": row.target_role,
                "status": row.status,
                "completion": row.completion,
                "updated_at": row.updated_at,
            } for row in resumes[:10]],
            "recent_analyses": [{
                "id": row.id,
                "resume_name": row.original_filename,
                "target_role": row.job_title,
                "overall_score": row.overall_score,
                "ats_score": row.ats_score,
                "status": row.status,
                "recommendations": row.recommendations[:3],
                "created_at": row.created_at,
            } for row in analyses[:10]],
            "recent_interviews": [{
                "id": row.id,
                "interview_type": row.interview_type,
                "target_role": row.target_role,
                "status": row.status,
                "overall_score": row.overall_score,
                "final_feedback": row.final_feedback,
                "created_at": row.created_at,
            } for row in interviews[:10]],
        })

    def patch(self, request, pk):
        employee = self.get_employee(pk)
        serializer = EmployeeStatusSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        employee.is_active = serializer.validated_data["is_active"]
        employee.save(update_fields=["is_active"])
        return Response(EmployeeSummarySerializer(employee).data)


class HRResumeAnalysisListView(APIView):
    """Return organization-wide resume results without exposing uploaded files."""

    permission_classes = [IsHR]

    def get(self, request):
        rows = ResumeAnalysis.objects.select_related("user").all()[:100]
        return Response([{
            "id": row.id,
            "employee_name": row.user.get_full_name() or row.user.username,
            "employee_email": row.user.email,
            "resume_name": row.original_filename,
            "target_role": row.job_title,
            "overall_score": row.overall_score,
            "ats_score": row.ats_score,
            "status": row.status,
            "created_at": row.created_at,
        } for row in rows])


class HRResumeAnalysisDetailView(APIView):
    """Return the complete report for one employee analysis to an HR user."""

    permission_classes = [IsHR]

    def get(self, request, pk):
        row = get_object_or_404(
            ResumeAnalysis.objects.select_related("user"),
            pk=pk,
            user__role=User.Role.EMPLOYEE,
        )
        return Response({
            "id": row.id,
            "employee_name": row.user.get_full_name() or row.user.username,
            "employee_email": row.user.email,
            "resume_name": row.original_filename,
            "target_role": row.job_title,
            "job_description": row.job_description,
            "overall_score": row.overall_score,
            "impact_score": row.impact_score,
            "clarity_score": row.clarity_score,
            "ats_score": row.ats_score,
            "status": row.status,
            "recommendations": row.recommendations,
            "detailed_report": row.detailed_report,
            "created_at": row.created_at,
        })


class HRInterviewListView(APIView):
    """Return completed and in-progress interview activity for HR review."""

    permission_classes = [IsHR]

    def get(self, request):
        rows = InterviewSession.objects.select_related("user", "builder_resume").all()[:100]
        return Response([{
            "id": row.id,
            "employee_name": row.user.get_full_name() or row.user.username,
            "employee_email": row.user.email,
            "interview_type": row.interview_type,
            "target_role": row.target_role,
            "experience_level": row.experience_level,
            "resume_title": row.builder_resume.title if row.builder_resume else "",
            "status": row.status,
            "overall_score": row.overall_score,
            "created_at": row.created_at,
            "completed_at": row.completed_at,
        } for row in rows])
