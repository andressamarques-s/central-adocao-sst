from django.db import migrations

# Perfis do cadastro de contatos. Leitor = equipe interna (não precisa de grupo); Editor e Administrador por grupo.
GRUPOS = ["Contatos - Editor", "Contatos - Administrador"]


def criar_grupos(apps, schema_editor):
    Group = apps.get_model("auth", "Group")
    for nome in GRUPOS:
        Group.objects.get_or_create(name=nome)


class Migration(migrations.Migration):
    dependencies = [
        ("auth", "0012_alter_user_first_name_max_length"),
        ("core", "0032_importacao_contatos"),
    ]

    operations = [migrations.RunPython(criar_grupos, migrations.RunPython.noop)]
