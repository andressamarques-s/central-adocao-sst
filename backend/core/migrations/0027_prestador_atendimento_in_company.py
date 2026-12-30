import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0026_contato_unidade'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='Prestador',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('codigo', models.CharField(max_length=20, unique=True)),
                ('nome', models.CharField(max_length=255)),
                ('razao_social', models.CharField(blank=True, max_length=255)),
                ('cidade', models.CharField(blank=True, max_length=100)),
                ('uf', models.CharField(blank=True, max_length=2)),
                ('atualizado_em', models.DateTimeField(auto_now=True)),
            ],
            options={'ordering': ['nome']},
        ),
        migrations.CreateModel(
            name='AtendimentoInCompany',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('empresa_codigo', models.CharField(max_length=20)),
                ('unidade_codigo', models.CharField(help_text='Código da unidade (ou o nome, quando não achada no cadastro)', max_length=255)),
                ('unidade_nome', models.CharField(max_length=255)),
                ('data', models.DateField()),
                ('prestador_codigo', models.CharField(blank=True, help_text='Vazio = clínica digitada, fora do cadastro do SOC', max_length=20)),
                ('prestador_nome', models.CharField(max_length=255)),
                ('observacao', models.TextField(blank=True)),
                ('criado_em', models.DateTimeField(auto_now_add=True)),
                ('cancelado_em', models.DateTimeField(blank=True, null=True)),
                ('cancelado_por', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to=settings.AUTH_USER_MODEL)),
                ('criado_por', models.ForeignKey(null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to=settings.AUTH_USER_MODEL)),
            ],
            options={
                'ordering': ['-data', 'unidade_nome'],
                'indexes': [models.Index(fields=['empresa_codigo', 'data'], name='core_atendi_empresa_d0d812_idx'),
                            models.Index(fields=['prestador_nome', 'data'], name='core_atendi_prestad_419888_idx')],
            },
        ),
    ]
