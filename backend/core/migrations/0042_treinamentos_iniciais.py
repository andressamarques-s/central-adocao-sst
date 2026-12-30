from django.db import migrations

# Os nove da antiga planilha "Treinamentos unidades". A exigência por tipo de empresa se ajusta na Administração.
INICIAIS = [
    ("carga", "Carga inicial e eSocial 2220"),
    ("questionario", "Questionário digital (NR 1)"),
    ("exames", "Exames ocupacionais"),
    ("epi", "Gestão de EPI"),
    ("ordens_servico", "Ordens de serviço"),
    ("plano_acao", "Plano de ação"),
    ("treinamentos", "Gestão de treinamentos"),
    ("meusoc", "Aplicativo MeuSOC"),
    ("evidencias", "Gestão de evidências"),
]


def criar(apps, schema_editor):
    Treinamento = apps.get_model("core", "Treinamento")
    for posicao, (modulo, nome) in enumerate(INICIAIS, start=1):
        Treinamento.objects.get_or_create(nome=nome, defaults={"modulo": modulo, "ordem": posicao * 10})


class Migration(migrations.Migration):
    dependencies = [("core", "0041_homologacao_treinamentos")]
    operations = [migrations.RunPython(criar, migrations.RunPython.noop)]
