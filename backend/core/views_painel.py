"""
Números do painel de treinamentos (Consultar treinamentos). Sai uma linha por unidade, com a situação de cada
treinamento; quem soma e agrupa é a tela, para o gestor montar os gráficos como quiser.

- Até 2026: como está na planilha de implantação (core/implantacao.py), só para consulta.
- De 2027 em diante: as instituições acompanhadas (core/instituicoes.py; com a lista vazia, todas as unidades ativas
  do SOC), e cada ano recomeça. As unidades da mesma instituição contam juntas, numa linha só. A União é a da unidade, quando ela tem uma
  própria; senão a do Campo institucional (sigla da Associação); senão a da empresa. Conta o treinamento obrigatório para o
  tipo da empresa; o opcional só se tiver previsão ou registro; o "não se aplica" fica de fora.
  As igrejas (empresa "XXX/IGRE" ou com nome terminado em IGREJAS) contam juntas, numa linha só: o que foi feito em qualquer uma vale para o grupo,
  e o "não se aplica" só tira o treinamento do grupo quando está marcado em todas.
"""
from collections import Counter, defaultdict
from io import BytesIO

from django.http import HttpResponse
from openpyxl import Workbook
from openpyxl.styles import Font
from rest_framework.response import Response

from .acesso import EXPORTAR
from .adocao import hoje, tipo_da_empresa
from .carteira import carteira_ativa, na_carteira
from .homologacao import exigencia
from .implantacao import ATRASADO as PLANILHA_ATRASADO, ORDEM, REALIZADO as PLANILHA_REALIZADO, TITULOS, _sigla_setor, situacoes
from .instituicoes import NAO_ACOMPANHAR, de_igrejas as _de_igrejas, do_soc, ligar
from .models import (CampoInstitucional, Carteira, DispensaTreinamento, Instituicao, PrevisaoTreinamento, RegistroTreinamento,
                     Treinamento, Unidade)
from .unidades import nome_busca
from .views_homologacao import Base, nome_de

ANO_DA_PLANILHA = 2026
REALIZADO, ATRASADO, PENDENTE = "realizado", "atrasado", "pendente"

UFS = {"ACRE": "AC", "ALAGOAS": "AL", "AMAPA": "AP", "AMAZONAS": "AM", "BAHIA": "BA", "CEARA": "CE",
       "DISTRITO FEDERAL": "DF", "ESPIRITO SANTO": "ES", "GOIAS": "GO", "MARANHAO": "MA", "MATO GROSSO": "MT",
       "MATO GROSSO DO SUL": "MS", "MINAS GERAIS": "MG", "PARA": "PA", "PARAIBA": "PB", "PARANA": "PR",
       "PERNAMBUCO": "PE", "PIAUI": "PI", "RIO DE JANEIRO": "RJ", "RIO GRANDE DO NORTE": "RN",
       "RIO GRANDE DO SUL": "RS", "RONDONIA": "RO", "RORAIMA": "RR", "SANTA CATARINA": "SC", "SAO PAULO": "SP",
       "SERGIPE": "SE", "TOCANTINS": "TO"}


def uf_de(texto):
    """"PR" para "PR", "pr" ou "Paraná"; vazio quando não dá para reconhecer."""
    valor = " ".join(nome_busca(texto).split())
    return valor if valor in UFS.values() else UFS.get(valor, "")


def _item(chave, situacao, prevista, realizada, quem):
    return {"t": chave, "situacao": situacao, "prevista": prevista, "realizada": realizada, "quem": quem or ""}


def _pessoas_das_carteiras():
    """({empresa inteira: pessoas}, {(empresa, unidade): pessoas}). A unidade conta para as duas pessoas da dupla."""
    inteiras, avulsas = defaultdict(set), defaultdict(set)
    for carteira in Carteira.objects.prefetch_related("usuarios", "empresas", "unidades"):
        pessoas = {nome_de(u) for u in carteira.usuarios.all()}
        for empresa in carteira.empresas.all():
            inteiras[empresa.codigo] |= pessoas
        for unidade in carteira.unidades.all():
            avulsas[(unidade.empresa_codigo, unidade.codigo)] |= pessoas
    return inteiras, avulsas


def _mais_comum(valores):
    contagem = Counter(v for v in valores if v)
    return contagem.most_common(1)[0][0] if contagem else ""


def _juntar(linhas, nome):
    """Uma linha só para várias unidades: o que foi feito em qualquer uma vale para todas."""
    por_treino = defaultdict(list)
    for linha in linhas:
        for item in linha["itens"]:
            por_treino[item["t"]].append(item)
    itens = []
    for opcoes in por_treino.values():
        feitos = [i for i in opcoes if i["situacao"] == REALIZADO]
        marcados = [i for i in opcoes if i["prevista"]]
        if feitos:
            itens.append(min(feitos, key=lambda i: i["realizada"]))  # o primeiro do ano
        elif marcados:
            itens.append(min(marcados, key=lambda i: i["prevista"]))  # a data mais próxima
        else:
            itens.append(opcoes[0])
    empresa = _mais_comum(i["empresa"] for i in linhas)  # a empresa da maioria das unidades dá o nome e a associação
    principal = next(i for i in linhas if i["empresa"] == empresa)
    return {**principal, "codigo": "", "nome": nome, "itens": itens,
            "uniao": _mais_comum(i["uniao"] for i in linhas), "uf": _mais_comum(i["uf"] for i in linhas),
            "cidade": principal["cidade"] if len({i["cidade"] for i in linhas}) == 1 else "",
            "responsaveis": sorted({p for i in linhas for p in i["responsaveis"]}),
            "fora": sorted(set.intersection(*(set(i["fora"]) for i in linhas)) - set(por_treino))}


def _juntar_igrejas(linhas):
    """Sem a lista de instituições: uma linha "Igrejas" por empresa de igrejas."""
    grupos, saida = defaultdict(list), []
    for linha in linhas:
        if _de_igrejas(linha["instituicao"]):
            grupos[linha["empresa"]].append(linha)
        else:
            saida.append(linha)
    return saida + [_juntar(igrejas, "Igrejas") for igrejas in grupos.values()]


def _juntar_pela_lista(linhas, destino, minhas):
    """Uma linha por instituição acompanhada, com tudo das unidades dela. Entra se alguma unidade é de quem pediu."""
    grupos = defaultdict(list)
    for linha in linhas:
        grupos[destino[(linha["empresa"], linha["codigo"])]].append(linha)
    saida = []
    for instituicao, juntas in grupos.items():
        if not any((i["empresa"], i["codigo"]) in minhas for i in juntas):
            continue
        if instituicao.igrejas:
            saida.append(_juntar(juntas, "Igrejas"))
        else:
            saida.append(_juntar(juntas, instituicao.nome) if len(juntas) > 1 else juntas[0])
    return saida


def do_sistema(usuario, ano, agrupar=True):
    """Regra de 2027 em diante. Devolve (treinamentos, unidades)."""
    dia = hoje()
    empresas, unidades = do_soc()
    pela_lista = agrupar and Instituicao.objects.exists()
    destino = ligar(empresas, unidades) if pela_lista else {}
    treinamentos = list(Treinamento.objects.filter(ativo=True))
    feitos = {(e, u, t): (data, quem) for e, u, t, data, quem in RegistroTreinamento.objects
              .filter(cancelado_em__isnull=True, data__year=ano).order_by("data", "id")
              .values_list("empresa_codigo", "unidade_codigo", "treinamento_id", "data", "instrutor")}
    previsoes = {(e, u, t): (data, quem) for e, u, t, data, quem in PrevisaoTreinamento.objects
                 .filter(cancelado_em__isnull=True, ano=ano)
                 .values_list("empresa_codigo", "unidade_codigo", "treinamento_id", "data", "instrutor")}
    dispensados = set(DispensaTreinamento.objects.filter(cancelado_em__isnull=True)
                      .values_list("empresa_codigo", "unidade_codigo", "treinamento_id"))
    inteiras, avulsas = _pessoas_das_carteiras()
    campos = {nome_busca(c.sigla): c.uniao for c in CampoInstitucional.objects.filter(uniao__isnull=False).select_related("uniao")}

    saida, minhas = [], set()
    for unidade in unidades:
        onde = (unidade.empresa_codigo, unidade.codigo)
        minha = na_carteira(usuario, *onde)
        if pela_lista:
            # A instituição conta com todas as unidades dela, mesmo as de outra carteira: o filtro vem depois de juntar
            if not getattr(destino[onde], "acompanhar", False):
                continue
        elif not minha:
            continue
        if minha:
            minhas.add(onde)
        empresa = empresas[unidade.empresa_codigo]
        tipo = tipo_da_empresa(empresa)
        itens, fora = [], []  # fora = os "não se aplica" da unidade
        for treinamento in treinamentos:
            chave = (unidade.empresa_codigo, unidade.codigo, treinamento.id)
            feito, previsto = feitos.get(chave), previsoes.get(chave)
            exigido = exigencia(treinamento, tipo)
            if chave in dispensados or exigido == Treinamento.NAO_SE_APLICA:
                fora.append(str(treinamento.id))
                continue
            if exigido == Treinamento.OPCIONAL and not (feito or previsto):
                continue
            prevista = previsto[0] if previsto else None
            situacao = REALIZADO if feito else ATRASADO if prevista and prevista < dia else PENDENTE
            itens.append(_item(str(treinamento.id), situacao, prevista, feito[0] if feito else None,
                               (feito or previsto or (None, ""))[1]))
        if not itens:
            continue
        sigla = _sigla_setor(empresa.nome)[0]
        uniao, origem = next(((u, de) for u, de in ((unidade.uniao, "Unidade"), (campos.get(sigla), "Campo institucional"),
                                                    (empresa.uniao, "Empresa")) if u), (None, ""))
        saida.append({"empresa": unidade.empresa_codigo, "codigo": unidade.codigo,
                      "instituicao": empresa.nome, "nome": unidade.nome, "uniao": uniao.nome if uniao else "",
                      "associacao": sigla, "origem_uniao": origem,
                      "uf": uf_de(unidade.uf), "cidade": unidade.cidade,
                      "responsaveis": sorted(inteiras.get(unidade.empresa_codigo, set())
                                             | avulsas.get((unidade.empresa_codigo, unidade.codigo), set())),
                      "itens": itens, "fora": fora})
    if pela_lista:
        saida = _juntar_pela_lista(saida, destino, minhas)
    elif agrupar:
        saida = _juntar_igrejas(saida)
    return [{"chave": str(t.id), "nome": t.nome} for t in treinamentos], saida


def da_planilha(usuario):
    """Até 2026: a planilha do ano, sem somar o que foi feito em anos anteriores. Devolve (treinamentos, unidades)."""
    situacao = {PLANILHA_REALIZADO: REALIZADO, PLANILHA_ATRASADO: ATRASADO}
    saida = []
    for u in situacoes(so_gerais=True, ate_ano=ANO_DA_PLANILHA, so_do_ano=True):
        if carteira_ativa(usuario) is not None and not any(
                na_carteira(usuario, s["empresa"], s["codigo"] or None) for s in u["unidades_soc"]):
            continue
        itens = []
        for m in u["modulos"]:
            feito = m["situacao"] == PLANILHA_REALIZADO
            itens.append(_item(m["chave"], situacao.get(m["situacao"], PENDENTE), m["data_prevista"],
                               m["data_realizacao"] if feito else None,
                               m["responsavel_realizacao"] if feito else m["responsavel_previsto"]))
        saida.append({"instituicao": u["empresas"][0] if u["empresas"] else "", "nome": u["nome"], "uniao": u["uniao"], "associacao": (u["campo"] or "").strip().upper(),
                      "uf": uf_de(u["estado"]), "cidade": u["cidade"],
                      "responsaveis": [u["responsavel"]] if u["responsavel"] else [], "itens": itens,
                      "fora": [c for c in ORDEM if c not in {i["t"] for i in itens}]})  # sem linha ou "não se aplica"
    return [{"chave": c, "nome": TITULOS[c]} for c in ORDEM], saida


class PainelTreinamentosView(Base):
    tela = "consulta_treinamentos"

    def get(self, request):
        anos = list(range(ANO_DA_PLANILHA, max(hoje().year, ANO_DA_PLANILHA + 1) + 1))
        pedido = str(request.query_params.get("ano") or "")
        ano = int(pedido) if pedido.isdigit() and int(pedido) in anos else min(max(hoje().year, anos[0]), anos[-1])
        treinamentos, unidades = da_planilha(request.user) if ano <= ANO_DA_PLANILHA else do_sistema(request.user, ano)
        return Response({"ano": ano, "anos": anos, "da_planilha": ano <= ANO_DA_PLANILHA, "hoje": hoje(),
                         "treinamentos": treinamentos, "unidades": unidades})


def _planilha(abas):
    """Excel com uma aba por (título, cabeçalho, linhas). Texto que começa com "=" continua texto."""
    livro = Workbook()
    livro.remove(livro.active)
    for titulo, cabecalho, linhas in abas:
        aba = livro.create_sheet(titulo)
        for linha in [cabecalho, *linhas]:
            aba.append(linha)
        for linha in aba.iter_rows():
            for celula in linha:
                if isinstance(celula.value, str):
                    celula.data_type = "s"
        for celula in aba[1]:
            celula.font = Font(bold=True)
        for coluna in aba.columns:
            aba.column_dimensions[coluna[0].column_letter].width = min(60, max(len(str(c.value or "")) for c in coluna) + 2)
        aba.freeze_panes = "A2"
    arquivo = BytesIO()
    livro.save(arquivo)
    return arquivo.getvalue()


def lista_de_unidades(usuario, ano):
    """As empresas e unidades que entram no previsto do ano, e quanto daria contando um só por CNPJ."""
    _, unidades = do_sistema(usuario, ano, agrupar=False)
    agrupadas = do_sistema(usuario, ano)[1]
    cnpjs = {(e, c): "".join(x for x in cnpj if x.isdigit())
             for e, c, cnpj in Unidade.objects.values_list("empresa_codigo", "codigo", "cnpj")}
    for u in unidades:
        u["cnpj"] = cnpjs.get((u["empresa"], u["codigo"]), "")
    mesmo_cnpj = defaultdict(int)
    for u in unidades:
        if u["cnpj"]:
            mesmo_cnpj[u["cnpj"]] += 1

    def contando(chave):
        """(linhas, previstos) juntando as unidades de mesma chave: o treinamento conta uma vez."""
        juntas = defaultdict(set)
        for u in unidades:
            juntas[chave(u)] |= {i["t"] for i in u["itens"]}
        return len(juntas), sum(len(itens) for itens in juntas.values())

    sozinha = lambda u: ("sem CNPJ", u["empresa"], u["codigo"])
    tem_lista = Instituicao.objects.exists()
    na_lista = {}
    if tem_lista:
        for chave, onde in ligar(*do_soc()).items():
            if isinstance(onde, str):
                na_lista[chave] = onde
            else:
                na_lista[chave] = onde.nome if onde.acompanhar else NAO_ACOMPANHAR
    como = "Pela lista de instituições" if tem_lista else "Igrejas agrupadas"
    resumo = [
        (f"{como} (como o painel conta)", len(agrupadas), sum(len(u["itens"]) for u in agrupadas)),
        ("Cada unidade do SOC, sem agrupar as igrejas", *contando(lambda u: (u["empresa"], u["codigo"]))),
        ("Um por CNPJ dentro de cada empresa", *contando(lambda u: (u["empresa"], u["cnpj"]) if u["cnpj"] else sozinha(u))),
        ("Um por CNPJ, mesmo que esteja em várias empresas", *contando(lambda u: u["cnpj"] or sozinha(u))),
    ]
    linhas = [[u["uniao"], u["origem_uniao"] or "Sem união", u["associacao"], u["empresa"], u["instituicao"], u["codigo"], u["nome"], u["cnpj"],
               mesmo_cnpj.get(u["cnpj"], 0) or "", len(u["itens"]),
               "Igrejas" if _de_igrejas(u["instituicao"]) else "", na_lista.get((u["empresa"], u["codigo"]), "")]
              for u in sorted(unidades, key=lambda u: (u["instituicao"], u["nome"]))]
    return _planilha([
        ("Resumo", [f"Como contar em {ano}", "Instituições", "Previstos"], [list(r) for r in resumo]),
        ("Empresas e unidades", ["União", "De onde vem a União", "Associação", "Código da empresa", "Empresa", "Código da unidade", "Unidade",
                                 "CNPJ", "Unidades com este CNPJ", "Treinamentos previstos", "Agrupada no painel em", "Na lista de instituições"], linhas),
    ])


class PainelUnidadesView(Base):
    tela = "consulta_treinamentos"
    acoes = {"get": EXPORTAR}

    def get(self, request):
        ano = max(hoje().year, ANO_DA_PLANILHA + 1)
        resposta = HttpResponse(lista_de_unidades(request.user, ano),
                                content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        resposta["Content-Disposition"] = f'attachment; filename="empresas-e-unidades-{ano}.xlsx"'
        return resposta
