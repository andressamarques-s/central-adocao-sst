from django.db import migrations, models

# EMPRESA TESTE, EMPRESA BASE - GHE e SST | BASE PRINCIPAL: ficam ativas, mas fora das telas gerais
CODIGOS = ["573623", "1615400"]


def marcar(apps, schema_editor):
    apps.get_model("core", "Empresa").objects.filter(codigo__in=CODIGOS).update(fora_das_telas_gerais=True)


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0034_unidade_uniao"),
    ]

    operations = [
        migrations.AddField(
            model_name="empresa",
            name="fora_das_telas_gerais",
            field=models.BooleanField(default=False, help_text="Não entra nos totais, listas e relatórios gerais (só aparece quando a empresa é escolhida)"),
        ),
        migrations.RunPython(marcar, migrations.RunPython.noop),
    ]
