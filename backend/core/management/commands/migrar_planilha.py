"""
Migra a planilha de contatos (aba BASE_DADOS do Apps Script) para o banco.

    python manage.py migrar_planilha dados/contatos_antigos.xlsx            # simulação (não grava)
    python manage.py migrar_planilha dados/contatos_antigos.xlsx --aplicar  # grava

Nunca grava sem simulação antes. Nunca cria Empresa nem Unidade: o que não casar com o SOC vai para o relatório.
Roteiro completo em docs/contatos-passo-a-passo.md. Testes: core/test_contatos_migracao.py.

Como a unidade é achada: o SOC repete a mesma unidade (mesmo CNPJ) em várias Empresas, então a busca é GLOBAL
(CNPJ primeiro, nome depois) e, quando sobra mais de uma, desempata por pistas (nome da unidade, nome da Empresa,
sigla da associação, unidade ativa). Se ainda ficar mais de uma, vai para a lista "ambíguas" e NÃO liga.
"""
import difflib
import json
import os
from collections import defaultdict

import openpyxl
import openpyxl.styles
import openpyxl.utils
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from core import contatos
from core.models import Empresa, Funcao, LogContato, Pessoa, Uniao, Unidade, Vinculo
from core.unidades import nome_busca

ABA = "BASE_DADOS"
SEM_FUNCAO = "Não informada"
# Cabeçalho da planilha (normalizado) -> chave do dict
CABECALHOS = {
    "uniao": "uniao", "associacao": "associacao", "unidade": "unidade", "cnpj": "cnpj",
    "telefone_unidade": "telefone_unidade", "nome": "nome", "funcao": "funcao",
    "telefone_contato": "telefone_contato", "email": "email", "status": "status",
}


def _celula(valor):
    """Texto da célula. Número inteiro vem como float no Excel (11912345678.0): tira o '.0'."""
    if isinstance(valor, float) and valor.is_integer():
        valor = int(valor)
    return contatos.texto(valor)


def ler_planilha(caminho):
    """
    Lê a aba BASE_DADOS (cabeçalho na linha 1) e devolve uma lista de dicts, um por contato, com as chaves:
    aba, uniao, associacao, unidade, cnpj, telefone_unidade, nome, funcao, telefone_contato, email, status.
    As colunas são achadas PELO NOME do cabeçalho (não pela posição). Linha sem nome é ignorada.
    """
    if not os.path.isfile(caminho):
        raise CommandError(f"Arquivo não encontrado: {caminho} (o caminho é relativo à pasta backend/)")
    try:
        planilha = openpyxl.load_workbook(caminho, data_only=True, read_only=True)
    except Exception as erro:  # arquivo corrompido, não é .xlsx, aberto em outro programa...
        raise CommandError(f"Não consegui abrir {caminho} como planilha .xlsx: {erro}")
    if ABA not in planilha.sheetnames:
        raise CommandError(f"A aba {ABA} não existe na planilha (abas: {', '.join(planilha.sheetnames)})")
    linhas_xlsx = planilha[ABA].iter_rows(values_only=True)
    cabecalho = next(linhas_xlsx, None) or ()
    coluna = {CABECALHOS[contatos.normalizar(h)]: i for i, h in enumerate(cabecalho) if contatos.normalizar(h) in CABECALHOS}
    faltando = [c for c in ("uniao", "associacao", "unidade", "nome", "email") if c not in coluna]
    if faltando:
        raise CommandError(f"Colunas não encontradas no cabeçalho de {ABA}: {', '.join(faltando)}")

    linhas = []
    for numero, row in enumerate(linhas_xlsx, start=2):  # a linha 1 é o cabeçalho
        linha = {chave: _celula(row[i]) if i < len(row) else "" for chave, i in coluna.items()}
        if not linha.get("nome"):
            continue
        linha["aba"] = ABA
        linha["linha_planilha"] = numero  # para achar a linha no Excel ao corrigir
        linhas.append(linha)
    return linhas


def _indice_unidades():
    """Índice GLOBAL das unidades do SOC: {"cnpj": {dígitos: [Unidade]}, "nome": {nome_busca: [Unidade]}}."""
    indice = {"cnpj": defaultdict(list), "nome": defaultdict(list)}
    for unidade in Unidade.objects.all():
        digitos = contatos.so_digitos(unidade.cnpj)
        if digitos:
            indice["cnpj"][digitos].append(unidade)
        indice["nome"][unidade.nome_busca].append(unidade)
    return indice


def _sem_sigla(texto):
    """'CX6 - COLÉGIO EXEMPLO JARDIM MODELO' -> 'COLÉGIO EXEMPLO JARDIM MODELO' (a sigla é uma palavra só)."""
    partes = contatos.texto(texto).split(" - ", 1)
    return partes[1] if len(partes) == 2 and " " not in partes[0].strip() else contatos.texto(texto)


def localizar_unidade(linha, empresas, indice):
    """
    Devolve (Unidade, candidatas). Unidade é None quando não achou (candidatas vazia) ou quando ficou ambíguo
    (candidatas com 2+ unidades, para revisão humana). `empresas` = {codigo: Empresa}; `indice` = _indice_unidades().
    Ordem: CNPJ (só dígitos) e, se nada casar, nome da unidade (com e sem a sigla). Depois desempata, nesta
    ordem, e para assim que sobrar uma: nome da unidade igual; nome da Empresa igual ao texto da planilha
    (casos como "UX8/SEDE - ... - 9111"); Empresa começando pela sigla da associação; unidade ativa.
    """
    candidatas = list(indice["cnpj"].get(contatos.so_digitos(linha.get("cnpj")), []))
    if not candidatas:
        for nome in (nome_busca(_sem_sigla(linha.get("unidade"))), nome_busca(linha.get("unidade"))):
            candidatas = list(indice["nome"].get(nome, []))
            if candidatas:
                break

    texto_unidade = contatos.normalizar(linha.get("unidade"))
    sigla = contatos.normalizar(linha.get("associacao"))
    nomes_unidade = {nome_busca(_sem_sigla(linha.get("unidade"))), nome_busca(linha.get("unidade"))}

    def nome_empresa(u):
        empresa = empresas.get(u.empresa_codigo)
        return contatos.normalizar(empresa.nome) if empresa else ""

    pistas = [
        lambda u: u.nome_busca in nomes_unidade,
        lambda u: nome_empresa(u) == texto_unidade,
        lambda u: bool(sigla) and nome_empresa(u).startswith(sigla),
        lambda u: u.ativa,
    ]
    for pista in pistas:
        if len(candidatas) <= 1:
            break
        filtradas = [u for u in candidatas if pista(u)]
        if filtradas:  # só afunila quando a pista não elimina todas
            candidatas = filtradas
    return (candidatas[0], candidatas) if len(candidatas) == 1 else (None, candidatas)


def planejar(linhas):
    """
    Só LÊ o banco (nunca grava). Devolve o plano e o relatório:
      pessoas              {email: {nome, telefone, tipo}}   (tipo GENERICO quando o e-mail parece de setor)
      vinculos             [{email, empresa_codigo, unidade_id, unidade_nome, funcao, status, uniao}]
      nao_encontradas      linhas sem nenhuma unidade correspondente no SOC (nunca criamos nada)
      ambiguas             linhas com 2+ unidades possíveis, mesmo após o desempate (revisão humana; não liga)
      sem_email            linhas sem e-mail válido (não viram pessoa)
      conflitos_nome       mesmo e-mail com nomes diferentes (vale o primeiro)
      possiveis_duplicados nomes iguais com e-mails diferentes (revisão humana; não junta)
      genericos_sugeridos  e-mails classificados como contato genérico
      uniao_por_empresa    {empresa_codigo: nome da união}
    """
    empresas = {e.codigo: e for e in Empresa.objects.all()}
    indice = _indice_unidades()
    plano = {
        "pessoas": {}, "vinculos": [], "nao_encontradas": [], "ambiguas": [], "sem_email": [], "conflitos_nome": [],
        "possiveis_duplicados": [], "genericos_sugeridos": [], "uniao_por_empresa": {}, "total_linhas": len(linhas),
    }
    vistos = set()
    for linha in linhas:
        email = contatos.email_normalizado(linha.get("email"))
        if not contatos.email_valido(email):
            plano["sem_email"].append(linha)
            continue
        unidade, candidatas = localizar_unidade(linha, empresas, indice)
        if not unidade:
            if candidatas:
                opcoes = [f"{empresas[u.empresa_codigo].nome if u.empresa_codigo in empresas else u.empresa_codigo}"
                          f" / {u.nome}" for u in candidatas]
                plano["ambiguas"].append({**linha, "candidatas": opcoes})
            else:
                plano["nao_encontradas"].append(linha)
            continue

        nome = linha["nome"]
        pessoa = plano["pessoas"].get(email)
        if pessoa is None:
            setor = contatos.setor_generico(email)
            plano["pessoas"][email] = {
                "nome": nome, "telefone": linha.get("telefone_contato", ""),
                "tipo": Pessoa.GENERICO if setor else Pessoa.PESSOAL,
            }
            if setor:
                plano["genericos_sugeridos"].append({"email": email, "setor": setor})
        elif contatos.normalizar(pessoa["nome"]) != contatos.normalizar(nome):
            plano["conflitos_nome"].append({"email": email, "mantido": pessoa["nome"], "descartado": nome})

        funcao = linha.get("funcao") or SEM_FUNCAO
        chave = (email, unidade.id, contatos.normalizar(funcao))
        if chave in vistos:  # a mesma linha repetida na planilha
            continue
        vistos.add(chave)
        status = Vinculo.INATIVO if contatos.normalizar(linha.get("status")) == "inativo" else Vinculo.ATIVO
        plano["vinculos"].append({
            "email": email, "empresa_codigo": unidade.empresa_codigo, "unidade_id": unidade.id,
            "unidade_nome": unidade.nome, "funcao": funcao, "status": status, "uniao": linha.get("uniao", ""),
        })
        if linha.get("uniao"):
            plano["uniao_por_empresa"].setdefault(unidade.empresa_codigo, linha["uniao"])

    por_nome = defaultdict(list)
    for email, dados in plano["pessoas"].items():
        por_nome[contatos.normalizar(dados["nome"])].append(email)
    plano["possiveis_duplicados"] = [{"nome": n, "emails": e} for n, e in por_nome.items()
                                     if len(e) > 1 and plano["pessoas"][e[0]]["tipo"] == Pessoa.PESSOAL]
    return plano


def _sugerir_unidades(linha, indice, quantas=3):
    """Unidades do SOC com nome parecido (difflib), para ajudar a corrigir a planilha. Só sugestão."""
    alvo = nome_busca(_sem_sigla(linha.get("unidade")))
    parecidos = difflib.get_close_matches(alvo, list(indice["nome"]), n=quantas, cutoff=0.6)
    return [f"{u.nome} ({u.empresa_codigo}/{u.codigo})" for nome in parecidos for u in indice["nome"][nome][:1]]


def gravar_relatorio(plano, caminho):
    """Planilha de divergências: uma aba por tipo, com a linha de origem na planilha e sugestões."""
    indice = _indice_unidades()
    base = ["Linha na planilha", "União", "Associação", "Unidade", "CNPJ", "Nome", "Função", "E-mail"]

    def basicas(l):
        return [l.get("linha_planilha"), l.get("uniao"), l.get("associacao"), l.get("unidade"), l.get("cnpj"),
                l.get("nome"), l.get("funcao"), l.get("email")]

    abas = [
        ("Sem e-mail válido", base + ["O que fazer"],
         [basicas(l) + ["Corrigir o e-mail na planilha (ou cadastrar depois na tela)"] for l in plano["sem_email"]]),
        ("Sem unidade no SOC", base + ["Unidades parecidas no SOC"],
         [basicas(l) + ["; ".join(_sugerir_unidades(l, indice)) or "nenhuma parecida"] for l in plano["nao_encontradas"]]),
        ("Ambíguas", base + ["Opções (empresa / unidade)"],
         [basicas(l) + ["; ".join(l["candidatas"])] for l in plano["ambiguas"]]),
        ("E-mail com nomes diferentes", ["E-mail", "Nome mantido", "Nome descartado"],
         [[c["email"], c["mantido"], c["descartado"]] for c in plano["conflitos_nome"]]),
        ("Possíveis duplicados", ["Nome", "E-mails"],
         [[d["nome"], ", ".join(d["emails"])] for d in plano["possiveis_duplicados"]]),
        ("Genéricos sugeridos", ["E-mail", "Setor sugerido"],
         [[g["email"], g["setor"]] for g in plano["genericos_sugeridos"]]),
    ]
    livro = openpyxl.Workbook()
    livro.remove(livro.active)
    for titulo, cabecalho, linhas in abas:
        aba = livro.create_sheet(f"{titulo[:25]} ({len(linhas)})"[:31])
        aba.append(cabecalho)
        for celula in aba[1]:
            celula.font = openpyxl.styles.Font(bold=True)
        for linha in linhas:
            aba.append(linha)
        for i, coluna in enumerate(aba.columns, start=1):
            largura = max((len(str(c.value or "")) for c in coluna[:200]), default=10)
            aba.column_dimensions[openpyxl.utils.get_column_letter(i)].width = min(max(largura + 2, 12), 70)
        aba.freeze_panes = "A2"
    os.makedirs(os.path.dirname(os.path.abspath(caminho)), exist_ok=True)
    livro.save(caminho)


def _registrar(acao, objeto, instancia, resumo):
    LogContato.objects.create(usuario=None, acao=acao, objeto=objeto, objeto_id=instancia.id,
                              campo="registro completo", valor_novo=json.dumps(resumo, ensure_ascii=False))


def aplicar(plano):
    """Grava o plano em transaction.atomic(), com get_or_create (idempotente) e um LogContato por registro novo."""
    criadas = {"pessoas": 0, "vinculos": 0}
    with transaction.atomic():
        unioes = {}
        for codigo, nome in plano["uniao_por_empresa"].items():
            uniao = unioes.get(nome) or Uniao.objects.get_or_create(
                nome_busca=contatos.normalizar(nome), defaults={"nome": nome})[0]
            unioes[nome] = uniao
            Empresa.objects.filter(codigo=codigo, uniao__isnull=True).update(uniao=uniao)  # não sobrescreve a existente

        pessoas = {}
        for email, dados in plano["pessoas"].items():
            pessoa, nova = Pessoa.objects.get_or_create(email=email, defaults={
                "nome": dados["nome"], "nome_busca": contatos.normalizar(dados["nome"]),
                "telefone": dados["telefone"], "tipo": dados["tipo"]})
            pessoas[email] = pessoa
            if nova:
                criadas["pessoas"] += 1
                _registrar("MIGRAÇÃO", "pessoa", pessoa, {"nome": pessoa.nome, "email": email, "tipo": pessoa.tipo})

        funcoes = {}
        for v in plano["vinculos"]:
            funcao = funcoes.get(v["funcao"]) or Funcao.objects.get_or_create(
                nome_busca=contatos.normalizar(v["funcao"]), defaults={"nome": v["funcao"]})[0]
            funcoes[v["funcao"]] = funcao
            vinculo, novo = Vinculo.objects.get_or_create(
                pessoa=pessoas[v["email"]], unidade_id=v["unidade_id"], funcao=funcao, defaults={"status": v["status"]})
            if novo:
                criadas["vinculos"] += 1
                _registrar("MIGRAÇÃO", "vinculo", vinculo, {"email": v["email"], "unidade": v["unidade_nome"],
                                                             "funcao": funcao.nome, "status": v["status"]})
    return criadas


class Command(BaseCommand):
    help = "Migra a planilha de contatos (aba BASE_DADOS) para o banco (simulação por padrão)."

    def add_arguments(self, parser):
        parser.add_argument("arquivo", help="Caminho do .xlsx da planilha")
        parser.add_argument("--aplicar", action="store_true", help="Grava de verdade (sem isso é só simulação)")
        parser.add_argument("--relatorio", metavar="ARQUIVO.xlsx",
                            help="Grava uma planilha com as divergências (linha de origem e sugestões)")

    def handle(self, *args, **opcoes):
        linhas = ler_planilha(opcoes["arquivo"])
        plano = planejar(linhas)
        if opcoes["relatorio"]:
            gravar_relatorio(plano, opcoes["relatorio"])
            self.stdout.write(f"Relatório de divergências gravado em {opcoes['relatorio']}")
        escrever = self.stdout.write
        escrever(f"Linhas lidas: {plano['total_linhas']}")
        escrever(f"Pessoas a criar/conferir: {len(plano['pessoas'])}  |  Vínculos: {len(plano['vinculos'])}")
        escrever(f"Genéricos sugeridos: {len(plano['genericos_sugeridos'])}")
        escrever(f"Sem e-mail válido (ficam de fora): {len(plano['sem_email'])}")
        for l in plano["sem_email"][:30]:
            escrever(f"   - {l.get('nome')} ({l.get('unidade')}): '{l.get('email')}'")
        escrever(f"Sem unidade correspondente no SOC (ficam de fora): {len(plano['nao_encontradas'])}")
        for l in plano["nao_encontradas"][:30]:
            escrever(f"   - {l.get('uniao')} / {l.get('associacao')} / {l.get('unidade')}  ({l.get('nome')})")
        escrever(f"Ambíguas, mais de uma unidade possível (ficam de fora, revisar): {len(plano['ambiguas'])}")
        vistas = set()
        for l in plano["ambiguas"]:
            if l["unidade"] in vistas:
                continue
            vistas.add(l["unidade"])
            escrever(f"   - {l.get('associacao')} / {l.get('unidade')}: {len(l['candidatas'])} opções, ex.: "
                     f"{'; '.join(l['candidatas'][:3])}")
            if len(vistas) >= 30:
                break
        escrever(f"Mesmo e-mail com nomes diferentes: {len(plano['conflitos_nome'])}")
        escrever(f"Possíveis duplicados (mesmo nome, e-mails diferentes; NÃO são juntados): {len(plano['possiveis_duplicados'])}")
        for d in plano["possiveis_duplicados"][:30]:
            escrever(f"   - {d['nome']}: {', '.join(d['emails'])}")
        if not opcoes["aplicar"]:
            escrever("Simulação: nada foi gravado. Confira o relatório e rode de novo com --aplicar.")
            return
        criadas = aplicar(plano)
        escrever(f"Gravado: {criadas['pessoas']} pessoas novas e {criadas['vinculos']} vínculos novos.")
