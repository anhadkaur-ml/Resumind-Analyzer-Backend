from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [("recruitment", "0003_application_matching_breakdown_recruitmentinterview")]
    operations = [migrations.AddField(
        model_name="candidate",
        name="owner",
        field=models.OneToOneField(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="candidate_profile", to=settings.AUTH_USER_MODEL),
    )]
