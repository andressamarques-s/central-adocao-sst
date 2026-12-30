"""
Contatos: planilha modelo, exportação e importação em massa (passo 6).

Uma linha da planilha = um vínculo (pessoa + unidade + função). A chave é e-mail + unidade + função, então importar a
mesma planilha de novo não duplica. A unidade vem pelo código da empresa e o código da unidade do SOC (a planilha
exportada já traz os dois, então exportar -> editar -> importar funciona).
"""
import io

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

from . import contatos as c
from . import contatos_servicos as servicos
from .models import Empresa, Funcao, Pessoa, Unidade, Vinculo

ABA = "Contatos"
COLUNAS = [  # (título, chave) -- quem preenche só vê nomes; os códigos do SOC nunca aparecem na planilha
    ("União", "uniao"), ("Associação", "associacao"), ("Unidade", "unidade_nome"), ("Nome", "nome"), ("E-mail", "email"),
    ("Telefone", "telefone"), ("Função", "funcao"), ("Tipo de e-mail", "tipo"), ("Status", "status"),
]
TIPO_PESSOA = "Pessoa"
TIPO_SETOR = "Setor (e-mail compartilhado)"
POR_TITULO = {c.normalizar(t): k for t, k in COLUNAS}
OBRIGATORIAS = ["associacao", "unidade_nome", "nome", "email", "funcao"]
LIMITE_LINHAS = 5000
LIMITE_ALTO_IMPACTO = 0.20  # avisa quando a importação altera mais de 20% dos vínculos existentes


class PlanilhaInvalida(Exception):
    pass


def _cabecalho(aba):
    aba.append([t for t, _ in COLUNAS])
    for celula in aba[1]:
        celula.font = Font(bold=True, color="FFFFFF")
        celula.fill = PatternFill("solid", fgColor="1F4E79")
        celula.alignment = Alignment(vertical="center")
    for i, (titulo, _) in enumerate(COLUNAS, start=1):
        aba.column_dimensions[get_column_letter(i)].width = max(len(titulo) + 4, 22)
    aba.freeze_panes = "A2"


def _salvar(livro):
    saida = io.BytesIO()
    livro.save(saida)
    return saida.getvalue()


def gerar_modelo():
    """Planilha vazia com listas em cascata: União > Associação (empresa do SOC) > Unidade, mais Função, Tipo e Status."""
    livro = openpyxl.Workbook()
    aba = livro.active
    aba.title = ABA
    _cabecalho(aba)

    triplas = servicos.hierarquia_unidades()  # (união, associação, unidade)
    unioes = sorted({t[0] for t in triplas})
    pares = sorted({(t[0], t[1]) for t in triplas})
    chaves = [(f"{u}|{a}", un) for u, a, un in triplas]  # já ordenadas por união, associação, unidade
    funcoes = list(Funcao.objects.values_list("nome", flat=True)) or [""]

    apoio = livro.create_sheet("Listas")
    apoio.append(["Funções", "", "Uniões", "", "União", "Associação", "", "União|Associação", "Unidade"])
    for k in range(max(len(funcoes), len(unioes), len(pares), len(chaves))):
        apoio.append([funcoes[k] if k < len(funcoes) else None, None, unioes[k] if k < len(unioes) else None, None,
                      pares[k][0] if k < len(pares) else None, pares[k][1] if k < len(pares) else None, None,
                      chaves[k][0] if k < len(chaves) else None, chaves[k][1] if k < len(chaves) else None])
    for celula in apoio[1]:
        celula.font = Font(bold=True)
    for letra, largura in (("A", 28), ("C", 16), ("E", 16), ("F", 52), ("H", 60), ("I", 52)):
        apoio.column_dimensions[letra].width = largura

    def lista(formula, coluna, estrita=False):
        validacao = DataValidation(type="list", formula1=formula, allow_blank=True, showErrorMessage=estrita)
        aba.add_data_validation(validacao)
        validacao.add(f"{coluna}2:{coluna}{LIMITE_LINHAS}")

    if triplas:
        np_, nc = len(pares) + 1, len(chaves) + 1
        lista(f"Listas!$C$2:$C${len(unioes) + 1}", "A", estrita=True)
        # Associação: só as da união escolhida na mesma linha
        lista(f"OFFSET(Listas!$F$2,MATCH($A2,Listas!$E$2:$E${np_},0)-1,0,COUNTIF(Listas!$E$2:$E${np_},$A2),1)", "B")
        # Unidade: só as da associação escolhida (dentro da união)
        lista(f'OFFSET(Listas!$I$2,MATCH($A2&"|"&$B2,Listas!$H$2:$H${nc},0)-1,0,COUNTIF(Listas!$H$2:$H${nc},$A2&"|"&$B2),1)', "C")
    lista(f"Listas!$A$2:$A${len(funcoes) + 1}", "G")  # Função pode ser nova: a lista só sugere
    lista(f'"{TIPO_PESSOA},{TIPO_SETOR}"', "H", estrita=True)
    lista('"Ativo,Inativo"', "I", estrita=True)

    instrucoes = livro.create_sheet("Instruções", 0)
    ex = triplas[0] if triplas else ("União", "Associação Exemplo", "Colégio Exemplo")
    for linha in [
        ["Como preencher"],
        ["1. Uma linha por pessoa e unidade. Quem responde por mais de uma unidade ocupa mais de uma linha, repetindo o e-mail."],
        ["2. Escolha na ordem: União, depois Associação, depois Unidade. Cada lista mostra só o que pertence à escolha anterior."],
        ["3. Se mudar a União de uma linha, escolha de novo a Associação e a Unidade."],
        ["4. Obrigatórios: Associação, Unidade, Nome, E-mail e Função."],
        [f"5. Tipo de e-mail: '{TIPO_PESSOA}' quando o e-mail é de uma pessoa (ex.: maria@...). "
         f"'{TIPO_SETOR}' quando é a caixa de um setor usada por várias pessoas (ex.: rh.abc@...). Na dúvida, deixe '{TIPO_PESSOA}'."],
        ["6. Para e-mail de setor, escreva o nome como [Setor] – [Sigla], ex.: RH – ABC."],
        ["7. Status: Ativo (padrão) ou Inativo. Nada é apagado: para tirar um contato, marque Inativo."],
        ["8. Importar a mesma linha de novo não duplica, só atualiza (a chave é e-mail + unidade + função)."],
        ["9. Depois de enviar, o sistema mostra uma prévia (o que será criado e atualizado) e só grava quando você confirmar."],
        [],
        [t for t, _ in COLUNAS],
        [ex[0], ex[1], ex[2], "RH – ABC", "rh.abc@exemplo.org", "(62) 3000-0000", "Recursos Humanos", TIPO_SETOR, "Ativo"],
        [ex[0], ex[1], ex[2], "Maria Souza", "maria.souza@exemplo.org", "(62) 99999-0000", "Diretor(a)", TIPO_PESSOA, "Ativo"],
    ]:
        instrucoes.append(linha)
    instrucoes["A1"].font = Font(bold=True, size=14)
    for celula in instrucoes[12]:
        celula.font = Font(bold=True)
    for letra in "ABCDEFGHI":
        instrucoes.column_dimensions[letra].width = 26
    return _salvar(livro)


def gerar_exportacao(vinculos):
    """.xlsx com uma linha por vínculo (a mesma busca da tela), no formato da planilha de importação."""
    livro = openpyxl.Workbook()
    aba = livro.active
    aba.title = ABA
    _cabecalho(aba)
    empresas = {e.codigo: e for e in Empresa.objects.select_related("uniao")}
    for v in vinculos:
        p, e = v.pessoa, empresas.get(v.unidade.empresa_codigo)
        aba.append([servicos._uniao_da_unidade(v.unidade, e) or servicos.SEM_UNIAO, e.nome if e else "", v.unidade.nome, p.nome, p.email, p.telefone, v.funcao.nome,
                    TIPO_SETOR if p.tipo == Pessoa.GENERICO else TIPO_PESSOA,
                    "Inativo" if v.status == Vinculo.INATIVO or not p.ativa else "Ativo"])
    return _salvar(livro)


def ler_arquivo(arquivo):
    """Lê o .xlsx enviado e devolve [(número da linha no Excel, dict)]. Levanta PlanilhaInvalida se não for a planilha modelo."""
    try:
        livro = openpyxl.load_workbook(arquivo, data_only=True, read_only=True)
    except Exception:
        raise PlanilhaInvalida("Não consegui abrir o arquivo. Envie a planilha modelo no formato .xlsx.")
    if ABA not in livro.sheetnames:
        raise PlanilhaInvalida(f"A aba '{ABA}' não existe. Use a planilha modelo.")
    linhas = livro[ABA].iter_rows(values_only=True)
    cabecalho = next(linhas, None) or ()
    coluna = {POR_TITULO[c.normalizar(t)]: i for i, t in enumerate(cabecalho) if c.normalizar(t) in POR_TITULO}
    faltando = [t for t, k in COLUNAS if k in OBRIGATORIAS and k not in coluna]
    if faltando:
        raise PlanilhaInvalida(f"Colunas não encontradas: {', '.join(faltando)}. Use a planilha modelo.")
    lidas = []
    for numero, row in enumerate(linhas, start=2):
        dados = {k: _celula(row[i]) if i < len(row) else "" for k, i in coluna.items()}
        if not any(dados.values()):
            continue  # linha em branco
        lidas.append((numero, dados))
        if len(lidas) > LIMITE_LINHAS:
            raise PlanilhaInvalida(f"A planilha tem mais de {LIMITE_LINHAS} linhas. Divida em arquivos menores.")
    if not lidas:
        raise PlanilhaInvalida("A planilha não tem nenhuma linha preenchida.")
    return lidas


def _celula(valor):
    if isinstance(valor, float) and valor.is_integer():
        valor = int(valor)  # código numérico vem como 1.0 no Excel
    return c.texto(valor)


def validar_e_prever(lidas):
    """
    Valida linha a linha e monta a prévia SEM gravar. Devolve {"validas", "erros", "previa"}.
    erros: [{"linha": 14, "mensagem": "linha 14: E-mail inválido"}]; previa: contagens e as primeiras linhas por ação.
    """
    validas, erros, vistos = [], [], set()
    contagem = {"criar": 0, "atualizar": 0, "sem_alteracao": 0}
    amostra = []
    for numero, dados in lidas:
        try:
            for campo in OBRIGATORIAS:
                if not dados.get(campo):
                    titulo = next(t for t, k in COLUNAS if k == campo)
                    raise servicos.ErroContato(f"{titulo} é obrigatório")
            chave = (c.email_normalizado(dados["email"]), c.normalizar(dados["associacao"]), c.normalizar(dados["unidade_nome"]), c.normalizar(dados["funcao"]))
            if chave in vistos:
                raise servicos.ErroContato("Linha repetida na planilha (mesmo e-mail, unidade e função)")
            vistos.add(chave)
            acao = servicos.upsert_contato(dados, None, simular=True)
        except servicos.ErroContato as erro:
            erros.append({"linha": numero, "mensagem": f"linha {numero}: {erro.mensagem}"})
            continue
        validas.append({**dados, "linha": numero})
        contagem[acao] += 1
        if len(amostra) < 200 and acao != "sem_alteracao":
            amostra.append({"linha": numero, "acao": acao, "nome": dados["nome"], "email": dados["email"],
                            "unidade": dados["unidade_nome"], "funcao": dados["funcao"]})
    existentes = Vinculo.objects.count()
    alterados = contagem["atualizar"]
    return {
        "validas": validas, "erros": erros,
        "previa": {**contagem, "total_lidas": len(lidas), "com_erro": len(erros), "amostra": amostra,
                   "vinculos_existentes": existentes,
                   "alto_impacto": existentes >= 20 and alterados / existentes > LIMITE_ALTO_IMPACTO},
    }


def gravar(validas, usuario):
    """Grava as linhas validadas em uma única transação (tudo ou nada). Devolve as contagens do que foi feito."""
    from django.db import transaction
    contagem = {"criar": 0, "atualizar": 0, "sem_alteracao": 0}
    with transaction.atomic():
        for dados in validas:
            contagem[servicos.upsert_contato(dados, usuario)] += 1
    return contagem
