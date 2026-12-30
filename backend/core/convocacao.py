"""
Convocação de exames (Exporta Dados 221202): exames exigidos de cada funcionário e quando refazer.

Regras do SOC aprendidas nos testes:
- até 10 funcionários por chamada (parâmetro `funcionarios`) e `periodo` (mm/aaaa) obrigatório;
- `periodo` = "vence até o fim deste mês": traz os vencidos e os que vencem até ali;
- com `nuncaRealizados=1` vêm também os exames nunca feitos (sem último pedido e sem "refazer"):
  aí a data é calculada aqui (admissão + periodicidade) e marcada como calculada;
- a data que vale é a do SOC: se estiver errada, a correção é feita lá.
"""
import calendar
import time
from collections import defaultdict
from datetime import date

from django.db import transaction

from .models import ConvocacaoExame, ExameDaFicha, Ficha, Foto
from .registros import linha_completa, para_data, para_inteiro, texto
from .unidades import mapa_por_nome, nome_busca

CODIGO_CONVOCACAO = "221202"
CODIGO_FUNCIONARIOS = "193228"
FUNCIONARIOS_POR_CHAMADA = 10
MESES_A_FRENTE = 6
# Afastados e em férias não fazem exame; quando voltam ficam ativos e entram de novo
SITUACOES_CONVOCADAS = ("Ativo", "Pendente")
# Código do exame clínico no SOC. O banco guarda todos os exames exigidos (histórico e auditoria), mas a tela
# de Convocação mostra só o clínico; os complementares aparecem só no relatório enviado às unidades.
CODIGO_EXAME_CLINICO = "CLINICO"

# Campos que, quando mudam, abrem uma versão nova (o resto é atualizado na versão atual)
CAMPOS_DA_VERSAO = ("refazer", "ultimo_pedido")


def somar_meses(dia, meses):
    mes = dia.month - 1 + meses
    ano, mes = dia.year + mes // 12, mes % 12 + 1
    return date(ano, mes, min(dia.day, calendar.monthrange(ano, mes)[1]))


def calcular_refazer(refazer, data_resultado, ultimo_pedido, data_admissao, periodicidade):
    """(data, calculada?). Sem data do SOC: último resultado/pedido ou admissão + periodicidade."""
    if refazer:
        return refazer, False
    base = data_resultado or ultimo_pedido or data_admissao
    if base and periodicidade:
        return somar_meses(base, periodicidade), True
    return None, False


def converter(r, por_nome):
    data_resultado, ultimo_pedido = para_data(r.get("DATARESULTADO")), para_data(r.get("ULTIMOPEDIDO"))
    data_admissao, periodicidade = para_data(r.get("DATAADMISSAO")), para_inteiro(r.get("PERIODICIDADE"))
    refazer, calculado = calcular_refazer(para_data(r.get("REFAZER")), data_resultado, ultimo_pedido,
                                          data_admissao, periodicidade)
    unidade = texto(r.get("UNIDADE"))
    return {
        "empresa_codigo": texto(r.get("CODIGOEMPRESA")), "funcionario_codigo": texto(r.get("CODIGOFUNCIONARIO")),
        "codigo_exame": texto(r.get("CODIGOEXAME")), "nome_exame": texto(r.get("EXAME")),
        "nome_funcionario": texto(r.get("NOME")), "situacao_funcionario": texto(r.get("SITUACAOFUNCIONARIO")),
        "unidade_nome": unidade, "unidade_codigo": por_nome.get(nome_busca(unidade), ""),
        "cnpj_unidade": texto(r.get("CNPJUNIDADE")), "setor": texto(r.get("SETOR")), "cargo": texto(r.get("CARGO")),
        "data_admissao": data_admissao, "ultimo_pedido": ultimo_pedido, "data_resultado": data_resultado,
        "tipo_ultimo_exame": texto(r.get("TIPOULTIMOEXAME")), "periodicidade": periodicidade,
        "refazer": refazer, "refazer_calculado": calculado, "origem": texto(r.get("ORIGEM"))[:255],
        "dados_soc": linha_completa(r),
    }


@transaction.atomic
def gravar(empresa, registros, funcionarios_consultados, agora, por_nome):
    """
    Grava a resposta da empresa. Só os funcionários que foram consultados com sucesso podem ter
    exames "removidos" (lote com erro não apaga nada). Devolve (novos, alterados, removidos).
    """
    recebidos = {}
    for r in registros:
        campos = converter(r, por_nome)
        if campos["funcionario_codigo"] and campos["codigo_exame"]:
            campos["empresa_codigo"] = campos["empresa_codigo"] or empresa
            recebidos[(campos["funcionario_codigo"], campos["codigo_exame"])] = campos

    atuais = {(c.funcionario_codigo, c.codigo_exame): c for c in
              ConvocacaoExame.objects.filter(empresa_codigo=empresa, substituido_em__isnull=True)}
    novos = alterados = removidos = 0
    for chave, campos in recebidos.items():
        atual = atuais.get(chave)
        if atual and all(getattr(atual, c) == campos[c] for c in CAMPOS_DA_VERSAO):
            for nome, valor in campos.items():
                setattr(atual, nome, valor)
            atual.visto_ate = agora
            atual.save()
            continue
        if atual:
            atual.substituido_em = agora
            atual.save(update_fields=["substituido_em"])
            alterados += 1
        else:
            novos += 1
        ConvocacaoExame.objects.create(**campos, visto_desde=agora, visto_ate=agora)

    consultados = set(funcionarios_consultados)
    for chave, atual in atuais.items():
        if chave not in recebidos and chave[0] in consultados:
            atual.substituido_em = agora
            atual.save(update_fields=["substituido_em"])
            removidos += 1
    return novos, alterados, removidos


def encerrar_fora_da_convocacao(empresa, convocados, agora):
    """
    Fecha as convocações atuais de quem deixou de ser convocado (inativado, afastado, em férias...):
    esses funcionários não são mais consultados, então a sincronização sozinha nunca as fecharia.
    Sem nenhum funcionário convocável (cadastro vazio por falha), não fecha nada.
    """
    if not convocados:
        return 0
    return (ConvocacaoExame.objects.filter(empresa_codigo=empresa, substituido_em__isnull=True)
            .exclude(funcionario_codigo__in=list(convocados)).update(substituido_em=agora))


def ajustes_validos(empresas):
    """
    {(empresa, funcionário, exame): AjusteConvocacao} dos ajustes em vigor. Um ajuste só vale enquanto o
    último pedido do SOC for o mesmo de quando foi feito: exame novo no SOC encerra o ajuste.
    """
    from .models import AjusteConvocacao
    atuais = {(c.empresa_codigo, c.funcionario_codigo, c.codigo_exame): c.ultimo_pedido for c in
              ConvocacaoExame.objects.filter(empresa_codigo__in=list(empresas), substituido_em__isnull=True)
              .only("empresa_codigo", "funcionario_codigo", "codigo_exame", "ultimo_pedido")}
    validos = {}
    for a in (AjusteConvocacao.objects.filter(empresa_codigo__in=list(empresas), encerrado_em__isnull=True)
              .select_related("criado_por")):
        chave = (a.empresa_codigo, a.funcionario_codigo, a.codigo_exame)
        if chave in atuais and atuais[chave] == a.ultimo_pedido_soc:
            validos[chave] = a
    return validos


def encerrar_ajustes_superados(empresa, agora):
    """Na sincronização: ajustes cujo exame ganhou um pedido mais novo no SOC terminam (fica o histórico)."""
    from .models import AjusteConvocacao
    atuais = {(c.funcionario_codigo, c.codigo_exame): c.ultimo_pedido for c in
              ConvocacaoExame.objects.filter(empresa_codigo=empresa, substituido_em__isnull=True)}
    encerrados = 0
    for a in AjusteConvocacao.objects.filter(empresa_codigo=empresa, encerrado_em__isnull=True):
        chave = (a.funcionario_codigo, a.codigo_exame)
        if chave in atuais and atuais[chave] != a.ultimo_pedido_soc:
            a.encerrado_em, a.motivo_encerramento = agora, "Exame mais novo registrado no SOC"
            a.save(update_fields=["encerrado_em", "motivo_encerramento"])
            encerrados += 1
    return encerrados


def funcionarios_ativos(empresa):
    codigos = []
    for dados in (Foto.objects.filter(modulo__codigo=CODIGO_FUNCIONARIOS, empresa_codigo=empresa, substituido_em__isnull=True)
                  .values_list("dados", flat=True)):
        if dados.get("SITUACAO") in SITUACOES_CONVOCADAS and dados.get("CODIGO"):
            codigos.append(str(dados["CODIGO"]))
    return sorted(codigos, key=lambda c: (len(c), c))


def buscar_empresa(cliente, modulo, empresa, hoje, pausa=0.3):
    """Consulta a empresa em lotes de 10 funcionários. Devolve (registros, consultados, erros)."""
    funcionarios = funcionarios_ativos(empresa)
    limite = somar_meses(hoje.replace(day=1), MESES_A_FRENTE)
    periodo = f"{limite.month:02d}/{limite.year}"
    registros, consultados, erros = [], [], []
    for inicio in range(0, len(funcionarios), FUNCIONARIOS_POR_CHAMADA):
        lote = funcionarios[inicio:inicio + FUNCIONARIOS_POR_CHAMADA]
        try:
            # Parâmetros sempre explícitos (conforme a documentação do 221202):
            # - nuncaRealizados e periodicosNuncaRealizados não podem ir juntos: fica só o primeiro;
            # - examesPendentes/convocaPendentesPCMSO desligados: pedido antigo sem resultado não segura
            #   uma pendência quando já houve exame mais novo;
            # - selecao 1 = não realizados do período + atrasados.
            registros += cliente.consultar(modulo, {
                "empresa": empresa, "empresaTrabalho": empresa, "funcionarios": ",".join(lote), "periodo": periodo,
                "nuncaRealizados": "1", "examesPendentes": "0", "convocaPendentesPCMSO": "0", "selecao": "1",
            })
            consultados += lote
        except Exception as erro:  # um lote com problema não para a empresa
            erros.append(f"lote {inicio // FUNCIONARIOS_POR_CHAMADA + 1}: {str(erro)[:150]}")
        finally:
            time.sleep(pausa)
    return registros, consultados, erros


# ----------------------------------------------------------------- leitura (telas)

def realizacoes(empresa):
    """{(funcionário, código do exame): [datas]} dos exames feitos (Controle de Exames)."""
    funcionario_da_ficha = dict(Ficha.objects.filter(empresa_codigo=empresa).values_list("sequencia_ficha", "funcionario_codigo"))
    feitos = defaultdict(list)
    for ficha, codigo, data in (ExameDaFicha.objects.filter(empresa_codigo=empresa, removido_no_soc__isnull=True)
                                .values_list("sequencia_ficha", "codigo_exame", "data_ficha")):
        funcionario = funcionario_da_ficha.get(ficha)
        if funcionario and data:
            feitos[(funcionario, codigo)].append(data)
    return feitos


def realizado_em(convocacao, feitos):
    """Data em que o exame previsto foi feito: primeiro exame do mesmo tipo depois do último pedido."""
    depois_de = convocacao.ultimo_pedido or convocacao.data_admissao or date.min
    datas = [d for d in feitos.get((convocacao.funcionario_codigo, convocacao.codigo_exame), []) if d > depois_de]
    return min(datas) if datas else None
