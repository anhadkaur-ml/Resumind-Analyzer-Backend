from django.core import mail
from django.test import TestCase, override_settings
from django.utils import timezone
from urllib.parse import parse_qs, urlparse
from rest_framework.test import APIClient

from accounts.models import Notification, User
from interviews.models import InterviewSession
from resumes.models import ResumeAnalysis


class AuthenticationFlowTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.signup_url = "/api/auth/signup/"
        self.login_url = "/api/auth/login/"
        self.profile_url = "/api/auth/profile/"

    def test_signup_and_login_return_the_stored_role(self):
        signup_response = self.client.post(
            self.signup_url,
            {
                "full_name": "Test Recruiter",
                "email": "recruiter@example.com",
                "password": "SecurePass482!",
                "password_confirm": "SecurePass482!",
                "role": "hr",
            },
            format="json",
        )
        self.assertEqual(signup_response.status_code, 201)
        self.assertEqual(signup_response.data["user"]["role"], "hr")

        login_response = self.client.post(
            self.login_url,
            {
                "email": "recruiter@example.com",
                "password": "SecurePass482!",
            },
            format="json",
        )
        self.assertEqual(login_response.status_code, 200)
        self.assertEqual(login_response.data["user"]["role"], "hr")
        self.assertIn("access", login_response.data)
        self.assertIn("refresh", login_response.data)

        access_token = login_response.data["access"]
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {access_token}")
        profile_response = self.client.get(self.profile_url)
        self.assertEqual(profile_response.status_code, 200)
        self.assertEqual(profile_response.data["full_name"], "Test Recruiter")
        self.assertEqual(profile_response.data["email"], "recruiter@example.com")
        self.assertEqual(profile_response.data["role"], "hr")

        # The frontend interceptor uses the refresh token to renew access after
        # a long-running interview page has been left open.
        refresh_response = self.client.post(
            "/api/auth/token/refresh/",
            {"refresh": login_response.data["refresh"]},
            format="json",
        )
        self.assertEqual(refresh_response.status_code, 200)
        self.assertIn("access", refresh_response.data)

    def test_profile_requires_authentication(self):
        response = self.client.get(self.profile_url)
        self.assertEqual(response.status_code, 401)

    @override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend", FRONTEND_URL="http://localhost:3000")
    def test_password_reset_request_and_confirmation(self):
        user = User.objects.create_user(username="reset-user", email="reset@example.com", password="OldSecurePass482!")
        response = self.client.post("/api/auth/password-reset/", {"email": user.email}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(mail.outbox), 1)
        reset_url = next(line for line in mail.outbox[0].body.splitlines() if line.startswith("http"))
        query = parse_qs(urlparse(reset_url).query)
        confirmed = self.client.post("/api/auth/password-reset/confirm/", {
            "uid": query["uid"][0], "token": query["token"][0],
            "password": "NewSecurePass593!", "password_confirm": "NewSecurePass593!",
        }, format="json")
        self.assertEqual(confirmed.status_code, 200, confirmed.data)
        user.refresh_from_db()
        self.assertTrue(user.check_password("NewSecurePass593!"))

    @override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
    def test_password_reset_does_not_reveal_unknown_email(self):
        response = self.client.post("/api/auth/password-reset/", {"email": "unknown@example.com"}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(mail.outbox), 0)

    def test_user_can_update_email_notification_preferences(self):
        user = User.objects.create_user(
            username="preferences",
            email="preferences@example.com",
            password="SecurePass482!",
        )
        self.client.force_authenticate(user)

        response = self.client.patch(
            self.profile_url,
            {
                "email_notifications_enabled": True,
                "email_resume_analysis": False,
                "email_resume_builder": True,
                "email_interview_results": False,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        user.refresh_from_db()
        self.assertFalse(user.email_resume_analysis)
        self.assertTrue(user.email_resume_builder)
        self.assertFalse(user.email_interview_results)

    def test_signup_rejects_mismatched_passwords(self):
        response = self.client.post(
            self.signup_url,
            {
                "full_name": "Test Employee",
                "email": "employee@example.com",
                "password": "SecurePass482!",
                "password_confirm": "DifferentPass482!",
                "role": "employee",
            },
            format="json",
        )
        self.assertEqual(response.status_code, 400)

    def test_notification_list_and_mark_all_read(self):
        user = User.objects.create_user(username="notify", email="notify@example.com", password="SecurePass482!", role="employee")
        Notification.objects.create(user=user, title="Report ready", message="Your report is ready.", link="/employee/reports/1")
        self.client.force_authenticate(user)

        listed = self.client.get("/api/auth/notifications/")
        self.assertEqual(listed.status_code, 200)
        self.assertEqual(listed.data["unread_count"], 1)
        self.assertEqual(len(listed.data["results"]), 1)

        marked = self.client.post("/api/auth/notifications/read-all/")
        self.assertEqual(marked.status_code, 200)
        self.assertTrue(Notification.objects.get(user=user).is_read)

    def test_hr_dashboard_returns_live_metrics_and_rejects_employees(self):
        hr = User.objects.create_user(username="hr", email="hr@example.com", password="SecurePass482!", role="hr")
        employee = User.objects.create_user(username="worker", email="worker@example.com", password="SecurePass482!", role="employee")
        ResumeAnalysis.objects.create(
            user=employee, resume_file="resumes/test.pdf", original_filename="test.pdf",
            job_title="Developer", overall_score=82, impact_score=80, clarity_score=81,
            ats_score=85, status="Good",
        )
        InterviewSession.objects.create(
            user=employee, interview_type="technical", target_role="Developer",
            experience_level="Entry level", questions=["Question"], status="completed",
            overall_score=78, completed_at=timezone.now(),
        )

        self.client.force_authenticate(hr)
        response = self.client.get("/api/auth/hr/dashboard/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["total_employees"], 1)
        self.assertEqual(response.data["resume_analyses"], 1)
        self.assertEqual(response.data["interviews_completed"], 1)
        self.assertIn("open_jobs", response.data)
        self.assertIn("total_candidates", response.data)

        self.client.force_authenticate(employee)
        self.assertEqual(self.client.get("/api/auth/hr/dashboard/").status_code, 403)

    def test_hr_can_create_employee_account(self):
        hr = User.objects.create_user(username="hr-create", email="hr-create@example.com", password="SecurePass482!", role="hr")
        self.client.force_authenticate(hr)
        response = self.client.post("/api/auth/hr/employees/", {
            "full_name": "New Employee", "email": "new.employee@example.com",
            "password": "SecurePass482!", "password_confirm": "SecurePass482!",
        }, format="json")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(User.objects.get(email="new.employee@example.com").role, "employee")

    def test_hr_can_review_and_deactivate_employee(self):
        hr = User.objects.create_user(username="hr-manage", email="hr-manage@example.com", password="SecurePass482!", role="hr")
        employee = User.objects.create_user(username="managed", email="managed@example.com", password="SecurePass482!", role="employee")
        self.client.force_authenticate(hr)

        detail = self.client.get(f"/api/auth/hr/employees/{employee.id}/")
        self.assertEqual(detail.status_code, 200)
        self.assertEqual(detail.data["email"], "managed@example.com")
        self.assertEqual(detail.data["analysis_count"], 0)

        changed = self.client.patch(
            f"/api/auth/hr/employees/{employee.id}/",
            {"is_active": False},
            format="json",
        )
        self.assertEqual(changed.status_code, 200)
        employee.refresh_from_db()
        self.assertFalse(employee.is_active)

        self.client.force_authenticate(user=None)
        login = self.client.post(self.login_url, {
            "email": "managed@example.com",
            "password": "SecurePass482!",
        }, format="json")
        self.assertEqual(login.status_code, 400)

    def test_employee_cannot_manage_another_employee(self):
        employee = User.objects.create_user(username="employee-one", email="employee-one@example.com", password="SecurePass482!", role="employee")
        other = User.objects.create_user(username="employee-two", email="employee-two@example.com", password="SecurePass482!", role="employee")
        self.client.force_authenticate(employee)
        response = self.client.patch(
            f"/api/auth/hr/employees/{other.id}/",
            {"is_active": False},
            format="json",
        )
        self.assertEqual(response.status_code, 403)

    def test_hr_can_open_complete_resume_analysis_report(self):
        hr = User.objects.create_user(username="hr-report", email="hr-report@example.com", password="SecurePass482!", role="hr")
        employee = User.objects.create_user(username="report-owner", email="report-owner@example.com", password="SecurePass482!", role="employee")
        analysis = ResumeAnalysis.objects.create(
            user=employee, resume_file="resumes/report.pdf", original_filename="report.pdf",
            job_title="Backend Developer", job_description="Django and REST APIs",
            overall_score=84, impact_score=82, clarity_score=81, ats_score=88,
            status="Strong", recommendations=["Add one more quantified result."],
            detailed_report={"summary": "Strong role alignment.", "strengths": ["Relevant Django experience"]},
        )
        self.client.force_authenticate(hr)

        response = self.client.get(f"/api/auth/hr/resume-analyses/{analysis.id}/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["employee_email"], "report-owner@example.com")
        self.assertEqual(response.data["impact_score"], 82)
        self.assertEqual(response.data["detailed_report"]["summary"], "Strong role alignment.")

        self.client.force_authenticate(employee)
        self.assertEqual(self.client.get(f"/api/auth/hr/resume-analyses/{analysis.id}/").status_code, 403)
