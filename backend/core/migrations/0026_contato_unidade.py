import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0025_parecer_por_ficha_e_ged_da_ficha'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='ContatoUnidade',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('empresa_codigo', models.CharField(max_length=20)),
                ('unidade_codigo', models.CharField(help_text='Código da unidade (ou o nome, quando não achada no cadastro)', max_length=255)),
                ('email', models.CharField(max_length=254)),
                ('criado_em', models.DateTimeField(auto_now_add=True)),
                ('criado_por', models.ForeignKey(null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to=settings.AUTH_USER_MODEL)),
            ],
            options={
                'constraints': [models.UniqueConstraint(fields=('empresa_codigo', 'unidade_codigo', 'email'), name='contato_unidade_unico')],
            },
        ),
    ]
