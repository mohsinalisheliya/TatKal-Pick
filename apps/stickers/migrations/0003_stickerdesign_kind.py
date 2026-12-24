from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("stickers", "0002_printprofile"),
    ]

    operations = [
        migrations.AddField(
            model_name="stickerdesign",
            name="kind",
            field=models.CharField(blank=True, default="", max_length=12),
        ),
    ]
