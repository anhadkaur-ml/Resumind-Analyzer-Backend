import logging

from django.conf import settings
from django.core.mail import send_mail

logger = logging.getLogger(__name__)


def send_candidate_stage_email(application):
    if application.stage not in {"shortlisted", "interview", "selected", "rejected"}:
        return False
    stage_label = application.get_stage_display()
    try:
        return bool(send_mail(
            f"Application update: {application.job.title}",
            f"Hello {application.candidate.full_name},\n\nYour application for {application.job.title} has moved to: {stage_label}.\n\nRegards,\nHR Team",
            settings.DEFAULT_FROM_EMAIL,
            [application.candidate.email],
            fail_silently=False,
        ))
    except Exception:
        logger.exception("Candidate stage email could not be sent for application %s", application.pk)
        return False
