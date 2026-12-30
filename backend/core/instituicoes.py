"""
Lista de instituições acompanhadas: quem conta no painel de treinamentos de 2027 em diante. O cadastro continua sendo o
SOC; a lista diz o que é acompanhado, ligada pelo CNPJ. É mantida na Administração (core/admin_instituicoes.py).

Cada unidade ativa do SOC cai, nesta ordem:
1. na escolha feita à mão (uma instituição, ou "não acompanhar");
2. se for de uma empresa de igrejas, no grupo de igrejas da Associação;
3. na instituição que tem o CNPJ dela;
4. em "A classificar", que não conta até alguém classificar.
Com a lista vazia, o painel conta todas as unidades do SOC, como antes.
"""
import csv
import io
import re

from django.db import transaction

from .implantacao import _sigla_setor
from .models import Empresa, Instituicao, Unidade, UnidadeClassificada
from .unidades import nome_busca

A_CLASSIFICAR, NAO_ACOMPANHAR = "A classificar", "Não acompanhada"
COLUNAS = ("CAMPO", "NOME", "CNPJ")


class PlanilhaInvalida(ValueError):
    pass


def digitos(valor):
    return "".join(c for c in str(valor or "") if c.isdigit())


def chave_de(associacao, nome):
    return f"{nome_busca(associacao)}|{nome_busca(nome)}"[:240]


def de_igrejas(nome_empresa):
    """No SOC há os dois jeitos: "ABC/IGRE - ASSOCIAÇÃO ..." e "AX1 - ASSOCIAÇÃO ... - IGREJAS" (ou "IGREJA").

    "Igreja" no meio do nome ("... DA IGREJA EXEMPLO ...") não conta: é o nome da própria instituição.
    """
    return bool(re.search(r"(^[^-/]*/\s*IGRE(JAS?)?\b)|([-–]\s*IGRE(JAS?)?\s*$)", nome_busca(nome_empresa)))


def do_soc():
    """({código: empresa}, [unidades]) que o painel considera: ativas e fora das bases de teste."""
    empresas = {e.codigo: e for e in Empresa.objects.filter(ativo=True, fora_das_telas_gerais=False).select_related("uniao")}
    unidades = list(Unidade.objects.filter(ativa=True, empresa_codigo__in=list(empresas)).select_related("uniao")
                    .order_by("nome", "codigo"))
    return empresas, unidades


def ligar(empresas, unidades):
    """{(empresa, unidade): a Instituicao dela, A_CLASSIFICAR ou NAO_ACOMPANHAR}."""
    lista = list(Instituicao.objects.all())
    por_id = {i.id: i for i in lista}
    por_cnpj = {c: i for i in lista for c in i.lista_de_cnpjs()}
    igrejas = {nome_busca(i.associacao): i for i in lista if i.igrejas}
    a_mao = {(e, u): i for e, u, i in
             UnidadeClassificada.objects.values_list("empresa_codigo", "unidade_codigo", "instituicao_id")}
    destino = {}
    for unidade in unidades:
        chave = (unidade.empresa_codigo, unidade.codigo)
        if chave in a_mao:
            destino[chave] = por_id.get(a_mao[chave], NAO_ACOMPANHAR)
            continue
        nome = empresas[unidade.empresa_codigo].nome
        achada = igrejas.get(_sigla_setor(nome)[0]) if de_igrejas(nome) else None
        destino[chave] = achada or por_cnpj.get(digitos(unidade.cnpj)) or A_CLASSIFICAR
    return destino


def a_classificar():
    """[(unidade, empresa)] que ainda não contam. Vazio enquanto a lista não foi importada."""
    if not Instituicao.objects.exists():
        return []
    empresas, unidades = do_soc()
    destino = ligar(empresas, unidades)
    return [(u, empresas[u.empresa_codigo]) for u in unidades if destino[(u.empresa_codigo, u.codigo)] == A_CLASSIFICAR]


def classificar(unidade, empresa, escolha, usuario):
    """escolha: "nova", "nao" ou o número de uma instituição. Devolve False quando não há o que fazer."""
    if escolha == "nao":
        instituicao = None
    elif escolha == "nova":
        instituicao = _nova(unidade, empresa)
    elif str(escolha).isdigit():
        instituicao = Instituicao.objects.filter(pk=escolha).first()
        if not instituicao:
            return False
    else:
        return False
    UnidadeClassificada.objects.update_or_create(
        empresa_codigo=unidade.empresa_codigo, unidade_codigo=unidade.codigo,
        defaults={"instituicao": instituicao, "por": usuario})
    return True


def _nova(unidade, empresa):
    associacao = _sigla_setor(empresa.nome)[0][:30]
    instituicao, criada = Instituicao.objects.get_or_create(
        chave=chave_de(associacao, unidade.nome), defaults={"nome": unidade.nome, "associacao": associacao})
    cnpj = digitos(unidade.cnpj)
    if criada and len(cnpj) == 14 and not any(cnpj in i.lista_de_cnpjs() for i in Instituicao.objects.all()):
        instituicao.cnpjs = cnpj
        instituicao.save(update_fields=["cnpjs"])
    return instituicao


def importar(conteudo):
    """
    Lê a planilha em CSV (colunas Campo, Nome e CNPJ; as outras são ignoradas). Linhas com o mesmo Campo e Nome são uma
    instituição só, com vários CNPJs. Só acrescenta: nada que já está na lista é alterado ou apagado.
    Devolve {"novas", "cnpjs", "problemas"}.
    """
    try:
        texto = conteudo.decode("utf-8-sig")
    except UnicodeDecodeError:
        texto = conteudo.decode("cp1252", errors="replace")  # CSV salvo pelo Excel
    primeira = texto.split("\n", 1)[0]
    leitor = csv.DictReader(io.StringIO(texto), delimiter=";" if primeira.count(";") > primeira.count(",") else ",")
    colunas = {nome_busca(c): c for c in leitor.fieldnames or [] if c}
    if not all(c in colunas for c in COLUNAS):
        raise PlanilhaInvalida("A planilha precisa ter as colunas Campo, Nome e CNPJ na primeira linha.")

    novas = incluidos = 0
    problemas = []
    with transaction.atomic():
        lista = {i.chave: i for i in Instituicao.objects.all()}
        dono = {c: i.chave for i in lista.values() for c in i.lista_de_cnpjs()}
        for numero, linha in enumerate(leitor, 2):
            campo, nome, cnpj = (" ".join(str(linha.get(colunas[c]) or "").split()) for c in COLUNAS)
            if not nome:
                continue
            campo, nome, cnpj = campo.upper()[:30], nome[:200], digitos(cnpj)
            chave = chave_de(campo, nome)
            instituicao = lista.get(chave)
            if not instituicao:
                igrejas = bool(campo) and bool(re.search(r"/\s*IGRE", nome_busca(nome)))
                instituicao = lista[chave] = Instituicao.objects.create(chave=chave, nome=nome, associacao=campo, igrejas=igrejas)
                novas += 1
            if cnpj and len(cnpj) != 14:
                problemas.append(f"Linha {numero}: CNPJ incompleto, ficou sem CNPJ.")
            elif cnpj and dono.get(cnpj, chave) != chave:
                problemas.append(f"Linha {numero}: esse CNPJ já está em outra instituição.")
            elif cnpj and cnpj not in dono:
                dono[cnpj] = chave
                instituicao.cnpjs = "\n".join([*instituicao.lista_de_cnpjs(), cnpj])
                instituicao.save(update_fields=["cnpjs"])
                incluidos += 1
    return {"novas": novas, "cnpjs": incluidos, "problemas": problemas}
