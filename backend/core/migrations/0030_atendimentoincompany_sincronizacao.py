from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0029_envio_conciliacao"),
    ]

    operations = [
        migrations.AddField(
            model_name="atendimentoincompany",
            name="sincronizacoes",
            field=models.PositiveSmallIntegerField(default=0),
        ),
        migrations.AddField(
            model_name="atendimentoincompany",
            name="sincronizado_em",
            field=models.DateTimeField(blank=True, null=True),
        ),
    ]
