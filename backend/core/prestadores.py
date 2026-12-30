"""
Cadastro de prestadores (clínicas) do SOC - Exporta Dados 222802, chamado com a conta principal e `ativo=1`
(uma chamada traz todos). Guarda só o necessário para escolher o prestador do atendimento in company.
"""
from django.db import transaction

from .models import Prestador

CODIGO_PRESTADORES = "222802"


def gravar_prestadores(registros):
    """Upsert da lista inteira. Prestador que saiu do SOC (inativado) continua gravado: atendimentos antigos o citam."""
    objetos = []
    for r in registros:
        codigo = str(r.get("codigoPrestador") or "").strip()
        nome = (r.get("nomePrestador") or r.get("razaoSocial") or "").strip()
        if codigo and nome:
            objetos.append(Prestador(codigo=codigo, nome=nome[:255], razao_social=(r.get("razaoSocial") or "").strip()[:255],
                                     cidade=(r.get("cidade") or "").strip()[:100], uf=(r.get("estado") or "").strip().upper()[:2]))
    with transaction.atomic():
        Prestador.objects.bulk_create(objetos, batch_size=500, update_conflicts=True, unique_fields=["codigo"],
                                      update_fields=["nome", "razao_social", "cidade", "uf", "atualizado_em"])
    return len(objetos)
