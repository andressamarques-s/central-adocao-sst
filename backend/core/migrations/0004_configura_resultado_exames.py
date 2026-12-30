from django.db import migrations


def configurar(apps, schema_editor):
    # O Exporta Dados "Resultado de exames por data da ficha todas empresas" usa "datafim" minúsculo
    Modulo = apps.get_model('core', 'Modulo')
    Modulo.objects.filter(codigo='201173').update(
        campo_data_fim='datafim',
        parametros_fixos={'codexame': 'todos'},
    )


def desfazer(apps, schema_editor):
    Modulo = apps.get_model('core', 'Modulo')
    Modulo.objects.filter(codigo='201173').update(campo_data_fim='dataFim', parametros_fixos={})


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0003_modulo_campos_data'),
    ]

    operations = [
        migrations.RunPython(configurar, desfazer),
    ]
