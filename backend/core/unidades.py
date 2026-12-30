"""
Cadastro de unidades (Exporta Dados 221150) e a ligação nome -> código.

Vários módulos trazem a unidade só pelo nome (agenda, vacinação, presença, atestados,
plano de ação). O nome é comparado sem acento, sem espaço sobrando e em maiúsculas.
Quando duas unidades da mesma empresa têm o mesmo nome, vale a ativa.
"""
import re
import unicodedata

from django.db import transaction

from .models import Unidade


def nome_busca(texto):
    texto = unicodedata.normalize("NFKD", str(texto or ""))
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", texto).strip().upper()


def gravar_unidades(registros):
    """Upsert do cadastro inteiro. Devolve (gravadas, ativas)."""
    objetos = [Unidade(
        empresa_codigo=str(r.get("CODIGOEMPRESA") or "").strip(), codigo=str(r.get("CODIGOUNIDADE") or "").strip(),
        nome=(r.get("NOMEUNIDADE") or "").strip(), nome_busca=nome_busca(r.get("NOMEUNIDADE")),
        cnpj=(r.get("CNPJUNIDADE") or "").strip(), cidade=(r.get("CIDADE") or "").strip(),
        uf=(r.get("UF") or "").strip()[:2], ativa=str(r.get("UNIDADEATIVA")) == "1",
    ) for r in registros if r.get("CODIGOEMPRESA") and r.get("CODIGOUNIDADE")]
    with transaction.atomic():
        Unidade.objects.bulk_create(
            objetos, batch_size=500, update_conflicts=True, unique_fields=["empresa_codigo", "codigo"],
            update_fields=["nome", "nome_busca", "cnpj", "cidade", "uf", "ativa", "atualizado_em"])
    return len(objetos), sum(o.ativa for o in objetos)


def mapa_por_nome(empresa):
    """{nome_busca: código} da empresa; a unidade ativa ganha quando o nome se repete."""
    mapa = {}
    for codigo, nome, ativa in (Unidade.objects.filter(empresa_codigo=empresa)
                                .order_by("ativa").values_list("codigo", "nome_busca", "ativa")):
        mapa[nome] = codigo  # ordenado por ativa: as ativas (True) vêm por último e prevalecem
    return mapa
