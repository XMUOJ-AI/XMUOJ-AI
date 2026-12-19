import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("submission", "0013_reconcile_existing_models"),
    ]

    operations = [
        migrations.CreateModel(
            name="PracticeReceipt",
            fields=[
                ("key_digest", models.CharField(max_length=64, primary_key=True, serialize=False)),
                ("submission", models.OneToOneField(on_delete=django.db.models.deletion.CASCADE,
                                                    related_name="+", to="submission.submission")),
            ],
            options={"db_table": "practice_receipt"},
        ),
    ]
