"""
Acesso vazio deixa de liberar quase todas as telas (decisão D27). Antes de a regra valer, grava nos cadastros que
dependiam dela (sem perfil, sem permissões individuais e sem a lista antiga) o que eles já viam, para ninguém perder
acesso. As listas abaixo são uma cópia de core/acesso.py no dia da migração, de propósito: telas criadas depois não
entram sozinhas.
"""
from django.db import migrations, models

C, I, A, X, E = "consulta", "inclusao", "alteracao", "exclusao", "exportar"
ERAM_LIBERADAS = {
    "inicio": [C], "adocao": [C, A], "relatorio": [C, E], "vidas": [C, I, X, E], "implantacao": [C, A],
    "exames": [C, E], "convocacao": [C, I, X, E], "envio_convocacao": [C, I, X, E], "in_company": [C, I, X, E],
    "epi": [C], "questionarios": [C, E], "treinamentos": [C], "usuarios": [C, E], "contatos": [C, I, A, E],
    "certificacao": [C, I, A, X, E], "atestados": [C],
}
GRUPOS_QUE_EDITAM_CONTATOS = ["Contatos - Editor", "Contatos - Administrador"]


def gravar_o_que_ja_viam(apps, schema_editor):
    Acesso = apps.get_model("core", "PerfilAcesso")
    gravados = 0
    for acesso in Acesso.objects.filter(perfil_permissoes__isnull=True, usuario__is_superuser=False):
        if acesso.permissoes or acesso.telas:
            continue
        permissoes = dict(ERAM_LIBERADAS)
        if not acesso.usuario.groups.filter(name__in=GRUPOS_QUE_EDITAM_CONTATOS).exists():
            permissoes["contatos"] = [C, E]
        acesso.permissoes = permissoes
        acesso.save(update_fields=["permissoes"])
        gravados += 1
    if gravados:
        print(f" {gravados} cadastro(s) de acesso receberam por escrito as telas que já viam", end="")


class Migration(migrations.Migration):

    dependencies = [("core", "0050_cobertura_de_riscos")]

    operations = [
        migrations.RunPython(gravar_o_que_ja_viam, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="perfilacesso",
            name="telas",
            field=models.JSONField(blank=True, default=list,
                                   help_text="Telas liberadas (chaves de core/acesso.py). Lista de antes dos perfis. Vazia = nenhuma tela"),
        ),
    ]
