from pathlib import Path
import re

from rest_framework import serializers

from .email_service import send_candidate_stage_email
from .models import Application, ApplicationStageHistory, Candidate, JobOpening, RecruitmentInterview


def normalize_skills(values):
    result = []
    for value in values or []:
        skill = str(value).strip()
        if skill and skill.casefold() not in {item.casefold() for item in result}:
            result.append(skill[:100])
    return result


class JobOpeningSerializer(serializers.ModelSerializer):
    application_count = serializers.IntegerField(read_only=True, default=0)
    applicants = serializers.SerializerMethodField()

    class Meta:
        model = JobOpening
        fields = ("id", "title", "department", "description", "required_skills", "experience_level", "employment_type", "deadline", "status", "application_count", "applicants", "created_at", "updated_at")
        read_only_fields = ("id", "application_count", "created_at", "updated_at")

    def validate_required_skills(self, value):
        return normalize_skills(value)

    def get_applicants(self, job):
        request = self.context.get("request")
        if not request or getattr(request.user, "role", None) != "hr":
            return []
        return [{"id": item.candidate_id, "name": item.candidate.full_name, "email": item.candidate.email, "stage": item.stage, "match_score": item.match_score} for item in job.applications.select_related("candidate").all()]


class CandidateSerializer(serializers.ModelSerializer):
    application_count = serializers.IntegerField(read_only=True, default=0)

    class Meta:
        model = Candidate
        fields = ("id", "full_name", "email", "phone", "skills", "experience_years", "resume", "notes", "application_count", "created_at", "updated_at")
        read_only_fields = ("id", "application_count", "created_at", "updated_at")

    def validate_skills(self, value):
        return normalize_skills(value)

    def validate_resume(self, upload):
        if upload and Path(upload.name).suffix.lower() not in {".pdf", ".doc", ".docx"}:
            raise serializers.ValidationError("Upload a PDF, DOC, or DOCX resume.")
        if upload and upload.size > 10 * 1024 * 1024:
            raise serializers.ValidationError("The resume must be 10 MB or smaller.")
        return upload


class RecruitmentInterviewSerializer(serializers.ModelSerializer):
    candidate_name = serializers.CharField(source="application.candidate.full_name", read_only=True)
    job_title = serializers.CharField(source="application.job.title", read_only=True)

    class Meta:
        model = RecruitmentInterview
        fields = ("id", "application", "candidate_name", "job_title", "status", "scheduled_at", "completed_at", "overall_score", "feedback", "created_at", "updated_at")
        read_only_fields = ("id", "candidate_name", "job_title", "created_at", "updated_at")

    def validate_overall_score(self, value):
        if value is not None and value > 100:
            raise serializers.ValidationError("The interview score cannot exceed 100.")
        return value


class ApplicationSerializer(serializers.ModelSerializer):
    candidate_name = serializers.CharField(source="candidate.full_name", read_only=True)
    candidate_email = serializers.CharField(source="candidate.email", read_only=True)
    job_title = serializers.CharField(source="job.title", read_only=True)
    stage_history = serializers.SerializerMethodField()
    interview = RecruitmentInterviewSerializer(read_only=True)

    class Meta:
        model = Application
        fields = ("id", "candidate", "candidate_name", "candidate_email", "job", "job_title", "stage", "match_score", "matched_skills", "missing_skills", "matching_breakdown", "hr_notes", "stage_history", "interview", "applied_at", "updated_at")
        read_only_fields = ("id", "match_score", "matched_skills", "missing_skills", "matching_breakdown", "stage_history", "interview", "applied_at", "updated_at")

    def get_stage_history(self, application):
        return [{
            "id": row.id,
            "from_stage": row.from_stage,
            "to_stage": row.to_stage,
            "note": row.note,
            "changed_by": row.changed_by.get_full_name() or row.changed_by.username,
            "created_at": row.created_at,
        } for row in application.stage_history.select_related("changed_by").order_by("-created_at", "-id").all()]

    def validate(self, attrs):
        job = attrs.get("job", getattr(self.instance, "job", None))
        if job and job.status == JobOpening.Status.CLOSED:
            raise serializers.ValidationError("Applications cannot be added to a closed job.")
        return attrs

    @staticmethod
    def calculate_match(candidate, job):
        candidate_map = {skill.casefold(): skill for skill in candidate.skills}
        required = normalize_skills(job.required_skills)
        matched = [skill for skill in required if skill.casefold() in candidate_map]
        missing = [skill for skill in required if skill.casefold() not in candidate_map]
        skill_score = round(len(matched) / len(required) * 70) if required else 0
        years = re.findall(r"\d+", job.experience_level or "")
        required_years = int(years[0]) if years else 0
        experience_score = 20 if not required_years else round(min(candidate.experience_years / required_years, 1) * 20)
        stopwords = {"and", "with", "from", "that", "this", "your", "will", "have", "role", "work", "team", "years", "build"}
        job_keywords = {word.casefold() for word in re.findall(r"[A-Za-z][A-Za-z+#.]{2,}", job.description or "") if word.casefold() not in stopwords}
        candidate_words = {word.casefold() for word in candidate.skills}
        candidate_words.update(word.casefold() for word in re.findall(r"[A-Za-z][A-Za-z+#.]{2,}", candidate.notes or ""))
        matched_keywords = sorted(job_keywords & candidate_words)
        keyword_score = round(min(len(matched_keywords) / max(min(len(job_keywords), 5), 1), 1) * 10) if job_keywords else 0
        score = min(skill_score + experience_score + keyword_score, 100)
        breakdown = {
            "skill_score": skill_score,
            "experience_score": experience_score,
            "keyword_score": keyword_score,
            "required_experience_years": required_years,
            "candidate_experience_years": candidate.experience_years,
            "matched_keywords": matched_keywords,
            "explanation": "Score combines required skills (70%), experience (20%), and job-description keywords (10%).",
        }
        return score, matched, missing, breakdown

    def create(self, validated_data):
        score, matched, missing, breakdown = self.calculate_match(validated_data["candidate"], validated_data["job"])
        application = Application.objects.create(**validated_data, match_score=score, matched_skills=matched, missing_skills=missing, matching_breakdown=breakdown)
        ApplicationStageHistory.objects.create(
            application=application,
            to_stage=application.stage,
            note="Application created.",
            changed_by=self.context["request"].user,
        )
        return application

    def update(self, instance, validated_data):
        previous_stage = instance.stage
        application = super().update(instance, validated_data)
        score, matched, missing, breakdown = self.calculate_match(application.candidate, application.job)
        application.match_score, application.matched_skills, application.missing_skills, application.matching_breakdown = score, matched, missing, breakdown
        application.save(update_fields=("match_score", "matched_skills", "missing_skills", "matching_breakdown", "updated_at"))
        if previous_stage != application.stage:
            ApplicationStageHistory.objects.create(
                application=application,
                from_stage=previous_stage,
                to_stage=application.stage,
                note=application.hr_notes[:300],
                changed_by=self.context["request"].user,
            )
            send_candidate_stage_email(application)
        return application
