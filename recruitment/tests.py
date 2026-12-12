from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from rest_framework.test import APIClient

from accounts.models import User
from unittest.mock import patch

from recruitment.models import Application, Candidate, JobOpening


class RecruitmentFlowTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.hr = User.objects.create_user(username="recruiter", email="recruiter@company.test", password="SecurePass482!", role="hr")
        self.employee = User.objects.create_user(username="employee", email="employee@company.test", password="SecurePass482!", role="employee")

    def test_hr_can_manage_job_candidate_application_and_stage(self):
        self.client.force_authenticate(self.hr)
        job_response = self.client.post("/api/recruitment/jobs/", {
            "title": "Backend Developer", "department": "Engineering",
            "description": "Build Django APIs.", "required_skills": ["Python", "Django", "REST"],
            "experience_level": "2-4 years", "employment_type": "Full time", "status": "published",
        }, format="json")
        self.assertEqual(job_response.status_code, 201)

        candidate_response = self.client.post("/api/recruitment/candidates/", {
            "full_name": "Aditi Sharma", "email": "aditi@example.com", "phone": "1234567890",
            "skills": '["Python", "Django"]', "experience_years": 3,
            "resume": SimpleUploadedFile("aditi.pdf", b"resume", content_type="application/pdf"),
        }, format="multipart")
        self.assertEqual(candidate_response.status_code, 201, candidate_response.data)

        application_response = self.client.post("/api/recruitment/applications/", {
            "candidate": candidate_response.data["id"], "job": job_response.data["id"], "stage": "applied",
        }, format="json")
        self.assertEqual(application_response.status_code, 201)
        self.assertGreater(application_response.data["match_score"], 67)
        self.assertEqual(application_response.data["missing_skills"], ["REST"])
        self.assertEqual(application_response.data["matching_breakdown"]["skill_score"], 47)

        with patch("recruitment.email_service.send_mail", return_value=1) as email_sender:
            updated = self.client.patch(f"/api/recruitment/applications/{application_response.data['id']}/", {
                "stage": "shortlisted", "hr_notes": "Proceed to technical interview.",
            }, format="json")
            email_sender.assert_called_once()
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(updated.data["stage"], "shortlisted")
        self.assertEqual(updated.data["stage_history"][0]["from_stage"], "applied")
        self.assertEqual(updated.data["stage_history"][0]["to_stage"], "shortlisted")

        interview = self.client.post("/api/recruitment/interviews/", {
            "application": application_response.data["id"], "status": "scheduled",
            "scheduled_at": "2026-12-08T10:00:00+05:30", "feedback": "Technical round",
        }, format="json")
        self.assertEqual(interview.status_code, 201, interview.data)
        refreshed = self.client.get(f"/api/recruitment/applications/{application_response.data['id']}/")
        self.assertEqual(refreshed.data["interview"]["status"], "scheduled")

        exported = self.client.get("/api/recruitment/export/?type=applications")
        self.assertEqual(exported.status_code, 200)
        self.assertEqual(exported["Content-Type"], "text/csv")
        self.assertIn(b"Aditi Sharma", exported.content)

    def test_employee_cannot_access_recruitment_workspace(self):
        self.client.force_authenticate(self.employee)
        self.assertEqual(self.client.get("/api/recruitment/jobs/").status_code, 403)
        self.assertEqual(self.client.get("/api/recruitment/candidates/").status_code, 403)
        self.assertEqual(self.client.get("/api/recruitment/applications/").status_code, 403)

    def test_closed_job_rejects_new_application(self):
        job = JobOpening.objects.create(title="Closed role", department="Engineering", description="Closed", status="closed", created_by=self.hr)
        candidate = Candidate.objects.create(full_name="Candidate", email="candidate@example.com", skills=["Python"])
        self.client.force_authenticate(self.hr)
        response = self.client.post("/api/recruitment/applications/", {"candidate": candidate.id, "job": job.id}, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertFalse(Application.objects.exists())
