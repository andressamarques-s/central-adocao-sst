"""
Ficha da unidade por frentes, no fluxo entre as equipes (Suporte, Analista NR1, Segurança e Enfermagem do Trabalho).

Duas coisas diferentes:
- USO do SOC: vem só dos dados sincronizados (a mesma régua da tela de Adoção: até 90 dias = em uso), em 7 módulos.
  A unidade fica Ativo, Atenção ou Ocioso pela parte desses módulos em uso (CORTES). Módulo que não se aplica à
  empresa, que não tem dado por unidade ou que está "em implantação" (até DIAS_DE_IMPLANTACAO depois do nosso
  treinamento daquele módulo) não conta nem a favor nem contra.
- ANDAMENTO: os passos de cada frente, cada um de um papel. O passo de treinamento do Suporte vem sozinho do
  "Registrar treinamento"; os outros a equipe marca na ficha (PassoFrente). Parte deles o sistema encontra sozinho
  (core/achados.py) e fica esperando a confirmação de alguém; se o dado confirmado some depois, o passo fica em alerta.
"""
from datetime import timedelta

from django.utils import timezone

from .achados import achados_da_unidade, documentos_legais, plano_de_acao, riscos_da_unidade
from .adocao import NAO_SE_APLICA, SO_EMPRESA, calcular_adocao_unidades, hoje
from .models import PassoFrente, RegistroTreinamento, Unidade

# Os módulos que medem o uso, na ordem do cabeçalho: (chave em core/adocao.py, nome na ficha)
MODULOS_DE_USO = [("exames", "Exames"), ("epi", "EPI"), ("plano_acao", "Plano de ação"), ("atestados", "Meu SOC"),
                  ("treinamentos", "Treinamentos"), ("ordem_servico", "Ordem de serviço"), ("evidencias", "Gestão de evidências")]

# Parte dos módulos considerados que precisa estar em uso. Com os 7 contando: Ativo com 5 ou mais, Atenção com 3 ou 4,
# Ocioso com 2 ou menos. Ajuste só aqui.
CORTES = [("ATIVO", 5 / 7), ("ATENCAO", 3 / 7)]
DIAS_DE_IMPLANTACAO = 30
EM_USO = ("ATIVO", "ATENCAO")
SEM_MEDIDA = {NAO_SE_APLICA, SO_EMPRESA, "PENDENTE"}  # situações de core/adocao.py que não dá para medir na unidade

# Frente do treinamento (Treinamento.modulo) -> módulo de uso que ele coloca em implantação
MODULO_DO_TREINAMENTO = {"exames": "exames", "epi": "epi", "plano_acao": "plano_acao", "meusoc": "atestados",
                         "treinamentos": "treinamentos", "ordens_servico": "ordem_servico", "evidencias": "evidencias"}

SUPORTE, SEGURANCA, ANALISTA, ENFERMEIRA = "suporte", "tecnico", "analista", "enfermeira"
TREINADA = "treinada"  # passo que vem do Registrar treinamento

# As frentes na ordem do fluxo. `modulo`: o módulo de uso mostrado no cartão (None: a frente não tem medida de uso).
FRENTES = [
    {"chave": "carga", "nome": "Carga inicial", "icone": "registrar", "modulo": None, "passos": [
        ("carga_feita", "Carga feita", SUPORTE), ("ghe_validado", "GHE validado nos cadastros", SEGURANCA), ("riscos_ghe", "Riscos incluídos nos GHEs", SEGURANCA)]},
    {"chave": "questionario", "nome": "Questionários digitais", "icone": "prancheta", "modulo": None, "passos": [
        ("configurado", "Configurado com a unidade", SUPORTE), ("questionario", "Questionário da unidade", SUPORTE),
        ("respostas", "Respostas acompanhadas", ANALISTA)]},
    {"chave": "evidencias", "nome": "Evidências e documentos legais", "icone": "consultar", "modulo": "evidencias", "passos": [
        (TREINADA, "Unidade treinada", SUPORTE), ("evidencias", "Evidências no SOCGED", SEGURANCA),
        ("documentos", "Documentos legais", SEGURANCA)]},
    {"chave": "exames", "nome": "Exames", "icone": "cruz", "modulo": "exames", "passos": [
        (TREINADA, "Clínica e unidade treinadas", SUPORTE), ("periodicos", "Exames periódicos acompanhados", ENFERMEIRA)]},
    {"chave": "epi", "nome": "EPI", "icone": "escudo", "modulo": "epi", "passos": [
        (TREINADA, "Unidade treinada", SUPORTE), ("entregas", "Entregas e validades acompanhadas", SEGURANCA)]},
    {"chave": "plano_acao", "nome": "Plano de ação", "icone": "acompanhamento", "modulo": "plano_acao", "passos": [
        (TREINADA, "Unidade treinada", SUPORTE), ("acoes", "Conclusão das ações acompanhada", SEGURANCA)]},
    {"chave": "ordens_servico", "nome": "Ordem de serviço", "icone": "atestados", "modulo": "ordem_servico", "passos": [
        (TREINADA, "Unidade treinada", SUPORTE), ("emissoes", "Emissões de ordem de serviço", SEGURANCA)]},
    {"chave": "meusoc", "nome": "Meu SOC (atestados)", "icone": "monitor", "modulo": "atestados", "passos": [
        (TREINADA, "Unidade treinada", SUPORTE), ("atestado", "Registro de atestado", SUPORTE)]},
]
POR_CHAVE = {f["chave"]: f for f in FRENTES}


ORIGEM = dict(PassoFrente.ORIGENS)


def nome_da_frente(chave):
    return POR_CHAVE[chave]["nome"] if chave in POR_CHAVE else ""


def texto_do_passo(frente, passo):
    return next((texto for chave, texto, _ in POR_CHAVE[frente]["passos"] if chave == passo), passo) if frente in POR_CHAVE else passo


def passo_manual(frente, passo):
    """O passo existe e é marcado na ficha (o de treinamento não: vem do Registrar treinamento)."""
    return frente in POR_CHAVE and passo != TREINADA and passo in {p for p, _, _ in POR_CHAVE[frente]["passos"]}


def treinamentos_por_frente(empresa, unidade, ano=None):
    """{frente: último RegistroTreinamento} dos treinamentos ligados a uma frente; com `ano`, só os dele."""
    ultimos = {}
    registros = (RegistroTreinamento.objects.filter(empresa_codigo=empresa, unidade_codigo=unidade, cancelado_em__isnull=True)
                 .exclude(treinamento__modulo="").select_related("treinamento").order_by("data", "id"))
    if ano:
        registros = registros.filter(data__year=ano)
    for r in registros:
        ultimos[r.treinamento.modulo] = r
    return ultimos


def uso_da_unidade(empresa, unidade, treinamentos=None):
    """Os 7 módulos com a situação de cada um e o status da unidade (ATIVO, ATENCAO, OCIOSO ou None sem medida)."""
    dia = hoje()
    treinamentos = treinamentos_por_frente(empresa, unidade) if treinamentos is None else treinamentos
    dados = calcular_adocao_unidades(empresa, dia - timedelta(days=365), dia, unidades=[unidade]).get(unidade)
    implantacao = {}
    for frente, registro in treinamentos.items():
        modulo = MODULO_DO_TREINAMENTO.get(frente)
        if modulo and registro.data > dia - timedelta(days=DIAS_DE_IMPLANTACAO):
            implantacao[modulo] = registro.data + timedelta(days=DIAS_DE_IMPLANTACAO)
    modulos = []
    for chave, nome in MODULOS_DE_USO:
        m = (dados or {}).get("modulos", {}).get(chave) or {"situacao": "SEM MOVIMENTO", "ultima": None, "dias": None}
        situacao = m["situacao"]
        if situacao not in EM_USO and situacao not in SEM_MEDIDA and chave in implantacao:
            situacao = "IMPLANTACAO"
        modulos.append({"chave": chave, "nome": nome, "situacao": situacao, "ultima": m["ultima"], "dias": m["dias"],
                        "implantacao_ate": implantacao.get(chave) if situacao == "IMPLANTACAO" else None,
                        "conta": situacao not in SEM_MEDIDA and situacao != "IMPLANTACAO"})
    considerados = [m for m in modulos if m["conta"]]
    em_uso = sum(m["situacao"] in EM_USO for m in considerados)
    status = None
    if considerados:
        parte = em_uso / len(considerados)
        status = next((nome for nome, corte in CORTES if parte >= corte - 1e-9), "OCIOSO")
    return {"status": status, "em_uso": em_uso, "considerados": len(considerados), "modulos": modulos}


def _feito(p):
    return {"id": p.id, "data": p.data, "autor": p.autor, "automatico": False, "origem": p.origem,
            "origem_nome": ORIGEM.get(p.origem, ""), "achado": p.achado}


def frentes_da_unidade(empresa, unidade, uso, treinamentos=None, ano=None):
    """
    Cada frente com o uso do seu módulo e os passos: `feito` (por quem e quando), `achado` (o que o sistema encontra
    agora, só nos passos automáticos) e `alerta` (confirmado a partir de um dado que não é mais encontrado).
    """
    ano = ano or hoje().year
    treinamentos = treinamentos_por_frente(empresa, unidade, ano) if treinamentos is None else treinamentos
    atual = ano == hoje().year  # ficha de outro ano é só consulta: sem sugestão e sem alerta
    achados = achados_da_unidade(empresa, unidade, ano) if atual else {}
    marcados = {}
    for p in PassoFrente.objects.filter(empresa_codigo=empresa, unidade_codigo=unidade, cancelado_em__isnull=True,
                                        data__year=ano).order_by("data", "id"):
        marcados[(p.frente, p.passo)] = p
    uso_por_modulo = {m["chave"]: m for m in uso["modulos"]}
    resultado = []
    for f in FRENTES:
        passos = []
        for chave, texto, papel in f["passos"]:
            achado = achados.get((f["chave"], chave))
            item = {"chave": chave, "texto": texto, "papel": papel, "feito": None, "alerta": False,
                    "achado": {**achado, "origem_nome": ORIGEM[achado["origem"]]} if achado else None}
            if chave == TREINADA:
                registro = treinamentos.get(f["chave"])
                if registro:
                    item["feito"] = {"data": registro.data, "autor": registro.instrutor, "automatico": True}
            elif (f["chave"], chave) in marcados:
                p = marcados[(f["chave"], chave)]
                item["feito"] = _feito(p)
                item["alerta"] = atual and bool(p.origem) and not achado
                if atual:
                    _anotar_sumico(p, item["alerta"])
            passos.append(item)
        frente = {"chave": f["chave"], "nome": f["nome"], "icone": f["icone"],
                  "uso": uso_por_modulo.get(f["modulo"]) if f["modulo"] else None, "passos": passos}
        if f["chave"] == "evidencias":
            frente["documentos"] = documentos_legais(empresa, unidade)
        if f["chave"] == "carga":
            frente["riscos"] = riscos_da_unidade(empresa, unidade)
        if f["chave"] == "plano_acao":
            nome = Unidade.objects.filter(empresa_codigo=empresa, codigo=unidade).values_list("nome", flat=True).first()
            frente["plano"] = plano_de_acao(empresa, nome or "")
        resultado.append(frente)
    return resultado


def _anotar_sumico(passo, sumiu):
    """Guarda quando o dado confirmado deixou de ser encontrado (vai para o histórico); volta a vazio se ele reaparecer."""
    if sumiu and not passo.sumiu_em:
        passo.sumiu_em = timezone.now()
    elif not sumiu and passo.sumiu_em:
        passo.sumiu_em = None
    else:
        return
    PassoFrente.objects.filter(pk=passo.pk).update(sumiu_em=passo.sumiu_em)
