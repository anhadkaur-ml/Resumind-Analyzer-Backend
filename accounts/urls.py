from django.urls import path
from rest_framework_simplejwt.views import TokenRefreshView

from .views import HRDashboardView, HREmployeeDetailView, HREmployeeListCreateView, HRInterviewListView, HRResumeAnalysisDetailView, HRResumeAnalysisListView, LoginView, NotificationListView, NotificationReadAllView, NotificationReadView, PasswordResetConfirmView, PasswordResetRequestView, ProfileView, SignupView


app_name = "accounts"

urlpatterns = [
    # Authentication and current-user profile endpoints.
    path("signup/", SignupView.as_view(), name="signup"),
    path("login/", LoginView.as_view(), name="login"),
    path("password-reset/", PasswordResetRequestView.as_view(), name="password-reset"),
    path("password-reset/confirm/", PasswordResetConfirmView.as_view(), name="password-reset-confirm"),
    # Axios uses this endpoint to renew an expired access token without asking
    # the employee to log in again during an interview.
    path("token/refresh/", TokenRefreshView.as_view(), name="token-refresh"),
    path("profile/", ProfileView.as_view(), name="profile"),
    path("hr/dashboard/", HRDashboardView.as_view(), name="hr-dashboard"),
    path("hr/employees/", HREmployeeListCreateView.as_view(), name="hr-employees"),
    path("hr/employees/<int:pk>/", HREmployeeDetailView.as_view(), name="hr-employee-detail"),
    path("hr/resume-analyses/", HRResumeAnalysisListView.as_view(), name="hr-resume-analyses"),
    path("hr/resume-analyses/<int:pk>/", HRResumeAnalysisDetailView.as_view(), name="hr-resume-analysis-detail"),
    path("hr/interviews/", HRInterviewListView.as_view(), name="hr-interviews"),

    # Notification bell endpoints.
    path("notifications/", NotificationListView.as_view(), name="notifications"),
    path("notifications/read-all/", NotificationReadAllView.as_view(), name="notifications-read-all"),
    path("notifications/<int:pk>/read/", NotificationReadView.as_view(), name="notification-read"),
]
