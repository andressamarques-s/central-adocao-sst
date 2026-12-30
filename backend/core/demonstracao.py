"""
Dados FICTÍCIOS que completam a demonstração (chamado por `manage.py popular_dados_ficticios`).

Cobrem as telas que não vivem só da movimentação: contatos, envio da convocação, exames in company, implantação e
chamados do suporte, usuários do SOC, ficha de homologação e certificação. Nada aqui vem de um cliente real.
"""
import hashlib
import json
import random
import zlib
from datetime import date, datetime, time, timedelta
from pathlib import Path

import pymupdf
from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone

from certificacao import store
from certificacao.declaracao import MARCA_DATA
from certificacao.gerador import LAYOUTS_DIR
from core.models import (AtendimentoInCompany, ChamadoSuporte, ContatoUnidade, ConvocacaoExame, CorrespondenciaInstituicao,
                         EnvioConvocacao, Empresa, EtapaAcompanhamento, Foto, Funcao, PassoFrente, Pessoa, Prestador,
                         RegistroAcompanhamento, TreinamentoImplantacao, Unidade, UsuarioSoc, UsuarioSocEmpresa, Vinculo)
from core import demonstracao_novas as novas
from core.planilha_suporte import MODULOS_IMPLANTACAO
from core.unidades import nome_busca

CODIGO_FUNCIONARIOS = "193228"
FUNCOES = ["Gestor(a) de RH", "Enfermeiro(a) do Trabalho", "Diretor(a) da unidade", "Coordenador(a) de SST", "Secretaria"]
PESSOAS = [("Marcos", "Tavares"), ("Letícia", "Prado"), ("Renato", "Câmara"), ("Sílvia", "Montenegro"), ("Otávio", "Brandão"),
           ("Patrícia", "Lins"), ("Wagner", "Siqueira"), ("Débora", "Furtado"), ("Cláudio", "Amaral"), ("Mirela", "Cavalcante"),
           ("Henrique", "Bastos"), ("Aline", "Rezende"), ("Gilberto", "Sarmento"), ("Natália", "Peixoto"), ("Rodrigo", "Vilela")]
DEMANDAS = ["Dúvida", "Erro", "Solicitação", "Treinamento"]
CATEGORIAS = ["Convocação de exames", "Emissão de ASO", "Cadastro de funcionários", "Acesso e senha", "Relatórios",
              "Gestão de EPI", "Questionário digital", "Plano de ação"]
ANALISTAS = ["Analista de Suporte A", "Analista de Suporte B", "Analista de Suporte C"]


def _slug(texto):
    return nome_busca(texto).lower().replace(" ", ".")


def _sigla(nome):
    partes = [p for p in nome_busca(nome).split() if p not in ("DE", "DA", "DO", "ASSOCIACAO", "REDE", "INSTITUTO", "HOSPITAL")]
    return (partes[-1] if partes else "EXE")[:6]


def _momento(dia):
    return timezone.make_aware(datetime.combine(dia, time(9, 0)))


def _hash(dados):
    return hashlib.sha256(json.dumps(dados, sort_keys=True, default=str).encode()).hexdigest()


def codigo_de(texto):
    """Código estável (4 dígitos) para setor e cargo, como o SOC os numera."""
    return str(1000 + zlib.crc32(texto.encode()) % 9000)


def foto_funcionario(modulo, agora, empresa, unidade, codigo, nome, setor, cargo, situacao, admissao, nascimento, alteracao):
    """Linha do cadastro de funcionários (Exporta Dados 193228) como a tela de Vidas ativas e a Convocação a leem."""
    dados = {"CODIGO": codigo, "NOME": nome, "CODIGOUNIDADE": unidade.codigo, "NOMEUNIDADE": unidade.nome,
             "NOMESETOR": setor, "NOMECARGO": cargo, "CODIGOSETOR": codigo_de(setor), "CODIGOCARGO": codigo_de(cargo),
             "SITUACAO": situacao,
             "DATA_ADMISSAO": admissao.isoformat(), "DATA_NASCIMENTO": nascimento.isoformat(),
             "DATA_DEMISSAO": alteracao.isoformat() if situacao == "Inativo" else "", "DATAULTALTERACAO": alteracao.isoformat()}
    return Foto(modulo=modulo, empresa_codigo=empresa, escopo="", chave=codigo, dados=dados, hash=_hash(dados),
                visto_desde=agora - timedelta(days=330), visto_ate=agora)


def complementar(cmd):
    """`cmd` é o comando que está populando (traz rng, hoje, agora e o usuário demo)."""
    rng, hoje, agora = cmd.rng, cmd.hoje, cmd.agora
    demo = cmd.demo
    unidades = list(Unidade.objects.order_by("empresa_codigo", "codigo"))
    empresas = {e.codigo: e for e in Empresa.objects.all()}
    por_empresa = {}
    for u in unidades:
        por_empresa.setdefault(u.empresa_codigo, []).append(u)
    _duplicidades(cmd, rng, agora)
    _contatos(rng, unidades, empresas, demo)
    _envio(rng, hoje, por_empresa, demo)
    _in_company(hoje, agora, por_empresa, demo)
    _implantacao(rng, hoje, agora, unidades, empresas, cmd.niveis, demo)
    _chamados(rng, hoje, agora, empresas, demo)
    _usuarios_soc(rng, hoje, agora, empresas)
    _homologacao(rng, hoje, agora, por_empresa, demo)
    _certificacao()
    novas.complementar(cmd, unidades, empresas, por_empresa)
    cmd.stdout.write("  Contatos, envios, in company, implantação, chamados, usuários do SOC, fichas e certificação criados")


# ---------------------------------------------------------------- vidas: alertas de cadastro
def _duplicidades(cmd, rng, agora):
    """Dois cadastros da mesma pessoa na mesma empresa e a mesma pessoa em duas empresas (alertas da tela de Vidas)."""
    for empresa in ("1001", "1003"):
        origem = (Foto.objects.filter(modulo__codigo=CODIGO_FUNCIONARIOS, empresa_codigo=empresa, dados__SITUACAO="Ativo")
                  .order_by("chave").first())
        if origem:
            dados = {**origem.dados, "CODIGO": origem.chave + "D", "DATA_ADMISSAO": (cmd.hoje - timedelta(days=40)).isoformat()}
            Foto.objects.create(modulo=origem.modulo, empresa_codigo=empresa, escopo="", chave=dados["CODIGO"], dados=dados,
                                hash=_hash(dados), visto_desde=agora - timedelta(days=40), visto_ate=agora)
    origem = (Foto.objects.filter(modulo__codigo=CODIGO_FUNCIONARIOS, empresa_codigo="1001", dados__SITUACAO="Ativo")
              .order_by("-chave").first())
    destino = Unidade.objects.filter(empresa_codigo="1002").first()
    if origem and destino:
        dados = {**origem.dados, "CODIGO": "1002" + origem.chave[-3:] + "X", "CODIGOUNIDADE": destino.codigo,
                 "NOMEUNIDADE": destino.nome}
        Foto.objects.create(modulo=origem.modulo, empresa_codigo="1002", escopo="", chave=dados["CODIGO"], dados=dados,
                            hash=_hash(dados), visto_desde=agora - timedelta(days=200), visto_ate=agora)


# ---------------------------------------------------------------- contatos das unidades
def _contatos(rng, unidades, empresas, demo):
    funcoes = [Funcao.objects.create(nome=n, nome_busca=nome_busca(n)) for n in FUNCOES]
    uso, n = set(), 0
    for u in unidades:
        for k in range(rng.choice((1, 2))):
            nome, sobrenome = PESSOAS[n % len(PESSOAS)]
            n += 1
            email = f"{_slug(nome)}.{_slug(sobrenome)}{n}@exemplo.org"
            pessoa = Pessoa.objects.create(nome=f"{nome} {sobrenome}", nome_busca=nome_busca(f"{nome} {sobrenome}"), email=email,
                                           telefone=f"(41) 9{rng.randint(1000, 9999)}-{rng.randint(1000, 9999)}", atualizado_por=demo)
            Vinculo.objects.create(pessoa=pessoa, unidade=u, funcao=funcoes[(n + k) % len(funcoes)], atualizado_por=demo)
            if n % 5 == 0 and len(uso) < 99:  # quem responde por duas unidades
                outra = next((x for x in unidades if x.empresa_codigo == u.empresa_codigo and x.id != u.id), None)
                if outra:
                    Vinculo.objects.create(pessoa=pessoa, unidade=outra, funcao=funcoes[0], atualizado_por=demo)
            ContatoUnidade.objects.get_or_create(empresa_codigo=u.empresa_codigo, unidade_codigo=u.codigo, email=email,
                                                 defaults={"criado_por": demo})
    for codigo, empresa in empresas.items():  # contato genérico (setor) em todas as unidades da empresa
        sigla = _sigla(empresa.nome)
        pessoa = Pessoa.objects.create(nome=f"RH – {sigla}", nome_busca=nome_busca(f"RH – {sigla}"), tipo=Pessoa.GENERICO,
                                       email=f"rh.{sigla.lower()}@exemplo.org", atualizado_por=demo)
        for u in unidades:
            if u.empresa_codigo == codigo:
                Vinculo.objects.create(pessoa=pessoa, unidade=u, funcao=funcoes[4], atualizado_por=demo)
                ContatoUnidade.objects.get_or_create(empresa_codigo=codigo, unidade_codigo=u.codigo, email=pessoa.email,
                                                     defaults={"criado_por": demo})


# ---------------------------------------------------------------- envio da convocação às unidades
def _envio(rng, hoje, por_empresa, demo):
    mes_atual = hoje.replace(day=1)
    mes_anterior = (mes_atual - timedelta(days=1)).replace(day=1)
    for empresa in ("1001", "1003"):
        for u in por_empresa[empresa][:3]:
            qtd = (ConvocacaoExame.objects.filter(empresa_codigo=empresa, unidade_codigo=u.codigo, codigo_exame="CLINICO",
                                                  substituido_em__isnull=True).count())
            email = ContatoUnidade.objects.filter(empresa_codigo=empresa, unidade_codigo=u.codigo).values_list("email", flat=True)
            for mes, dias_atras, sucesso in ((mes_anterior, 38, True), (mes_atual, 6, u is not por_empresa[empresa][2])):
                envio = EnvioConvocacao.objects.create(
                    empresa_codigo=empresa, unidade_codigo=u.codigo, unidade_nome=u.nome, mes=mes,
                    remetente="saude.ocupacional@exemplo.org", destinatarios=", ".join(email[:2]),
                    assunto=f"Convocação de exames · {u.nome} · {mes:%m/%Y}",
                    corpo="Olá! Segue em anexo a relação dos funcionários com exames clínicos a realizar. (mensagem de exemplo)",
                    funcionarios=qtd, enviado_por=demo, sucesso=sucesso,
                    erro="" if sucesso else "Falha de conexão com o servidor de e-mail (exemplo).")
                EnvioConvocacao.objects.filter(pk=envio.pk).update(enviado_em=timezone.now() - timedelta(days=dias_atras))


# ---------------------------------------------------------------- exames in company
def _in_company(hoje, agora, por_empresa, demo):
    prestadores = list(Prestador.objects.order_by("codigo"))
    for k, empresa in enumerate(("1001", "1003", "1005", "1002")):
        for i, u in enumerate(por_empresa[empresa][:2]):
            prestador = prestadores[(k + i) % len(prestadores)]
            for dias, sinc in ((-(18 + 7 * i + k), 3), (9 + 6 * i + k, 0)):
                AtendimentoInCompany.objects.create(
                    empresa_codigo=empresa, unidade_codigo=u.codigo, unidade_nome=u.nome, data=hoje + timedelta(days=dias),
                    prestador_codigo=prestador.codigo, prestador_nome=prestador.nome, criado_por=demo,
                    observacao="Atendimento de exemplo: a clínica vai até a unidade.",
                    sincronizacoes=sinc, sincronizado_em=agora if sinc else None)


# ---------------------------------------------------------------- implantação e suporte
def _implantacao(rng, hoje, agora, unidades, empresas, niveis, demo):
    for u in unidades:
        empresa = empresas[u.empresa_codigo]
        nivel = niveis.get(u.empresa_codigo, 0.5)
        responsavel = ANALISTAS[int(u.codigo) % len(ANALISTAS)]
        for m in MODULOS_IMPLANTACAO:
            sorteio = rng.random()
            campos = {"ano": hoje.year, "cnpj": "".join(c for c in u.cnpj if c.isdigit()), "instituicao": u.nome,
                      "perfil": "HOSP" if empresa.tipo == "hospital" else "SEDE", "uniao": empresa.uniao.nome if empresa.uniao else "",
                      "campo": _sigla(empresa.nome), "cidade": u.cidade, "estado": u.uf, "responsavel_unidade": responsavel,
                      "modulo": m["chave"], "lido_em": agora, "responsavel_previsto": responsavel}
            if sorteio < 0.05:
                TreinamentoImplantacao.objects.create(**campos, situacao_planilha="NÃO SE APLICA")
            elif sorteio < 0.10 + nivel * 0.6:
                feito = hoje - timedelta(days=rng.randint(8, 260))
                TreinamentoImplantacao.objects.create(**campos, situacao_planilha="SIM", data_prevista=feito - timedelta(days=5),
                                                      data_realizacao=feito, responsavel_realizacao=responsavel)
            elif sorteio < 0.10 + nivel * 0.6 + (1 - nivel) * 0.45:
                TreinamentoImplantacao.objects.create(**campos, situacao_planilha="NÃO", data_prevista=hoje - timedelta(days=rng.randint(6, 120)))
            else:
                TreinamentoImplantacao.objects.create(**campos, situacao_planilha="NÃO", data_prevista=hoje + timedelta(days=rng.randint(5, 90)))


def _chamados(rng, hoje, agora, empresas, demo):
    for e in empresas.values():
        CorrespondenciaInstituicao.objects.create(nome_busca=nome_busca(e.nome), nome=e.nome.upper(), empresa_codigo=e.codigo, definido_por=demo)
    CorrespondenciaInstituicao.objects.create(nome_busca=nome_busca("Clínica Parceira Exemplo"), nome="CLÍNICA PARCEIRA EXEMPLO",
                                              nao_cliente=True, definido_por=demo)
    nomes = [e.nome.upper() for e in empresas.values()]
    pesos = [6, 4, 5, 2, 4, 1]
    linhas = {}
    for _ in range(95):
        inicio = hoje - timedelta(days=rng.randint(1, 390))
        instituicao = "CLÍNICA PARCEIRA EXEMPLO" if rng.random() < 0.05 else rng.choices(nomes, pesos[:len(nomes)])[0]
        linhas[inicio.year] = linhas.get(inicio.year, 0) + 1
        minutos = rng.choice((15, 20, 30, 45, 60, 90, 120, 180))
        ChamadoSuporte.objects.create(ano=inicio.year, linha=linhas[inicio.year], numero=str(10000 + len(linhas) * 1000 + linhas[inicio.year]),
                                      status="Concluído", instituicao=instituicao, demanda=rng.choice(DEMANDAS),
                                      categoria=rng.choice(CATEGORIAS), data_inicial=inicio,
                                      data_final=inicio + timedelta(days=rng.choice((0, 0, 1, 2))), minutos=minutos, lido_em=agora)


# ---------------------------------------------------------------- usuários do SOC
def _usuarios_soc(rng, hoje, agora, empresas):
    codigos = list(empresas)
    for i in range(22):
        nome, sobrenome = PESSOAS[i % len(PESSOAS)]
        automatico = i in (7, 15)
        login = f"{_slug(nome)}{rng.randint(1700000000, 1799999999)}" if automatico else f"{_slug(nome)}.{_slug(sobrenome)}{i}"
        faixa = i % 4
        ultimo = None if faixa == 0 and i % 8 == 0 else hoje - timedelta(days=rng.randint(1, 30) if faixa < 2 else rng.randint(100, 420))
        usuario = UsuarioSoc.objects.create(codigo=str(5000 + i), login=login, nome=f"{nome} {sobrenome}", email=f"{login}@exemplo.org",
                                            ultimo_acesso=ultimo, usuario_ativo=i % 11 != 10, todas_empresas=i in (0, 9),
                                            login_automatico=automatico, empresas_lidas=True, lido_em=agora)
        if not usuario.todas_empresas:
            for codigo in rng.sample(codigos, rng.randint(1, 3)):
                UsuarioSocEmpresa.objects.create(usuario=usuario, empresa_codigo=codigo, empresa_nome=empresas[codigo].nome,
                                                 empresa_ativa=codigo != "1006" or i % 2 == 0)


# ---------------------------------------------------------------- ficha de homologação
def _homologacao(rng, hoje, agora, por_empresa, demo):
    escopo = [(e, u) for e in ("1001", "1003", "1005", "1002", "1004") for u in por_empresa[e][:3]]
    for i, (empresa, u) in enumerate(escopo):
        base = dict(empresa_codigo=empresa, unidade_codigo=u.codigo, autor="Demo", criado_por=demo)
        inicio = hoje - timedelta(days=120 - i * 6)
        pipeline = max(0, min(4, 4 - i // 2))
        RegistroAcompanhamento.objects.create(**base, area="suporte", data=inicio, tipo="nivel", texto="Nível definido.", valor=min(4, 1 + (4 - pipeline) // 2 + 0))
        RegistroAcompanhamento.objects.create(**base, area="suporte", data=inicio, tipo="pipeline", texto="Contato inicial feito.", valor=0)
        RegistroAcompanhamento.objects.create(**base, area="suporte", data=inicio + timedelta(days=9), tipo="atividade",
                                              metodo=("E-mail", "WhatsApp", "Ligação")[i % 3], frente=("exames", "epi", "carga")[i % 3],
                                              texto="Alinhamos com a unidade a rotina de uso e combinamos o treinamento. (exemplo)")
        RegistroAcompanhamento.objects.create(**base, area="enfermeira", data=inicio + timedelta(days=21), tipo="nota", frente="exames",
                                              texto="Convocação periódica acompanhada; duas pessoas sem data de retorno. (exemplo)")
        if pipeline:
            RegistroAcompanhamento.objects.create(**base, area="suporte", data=inicio + timedelta(days=30), tipo="pipeline",
                                                  texto="Avançou de etapa.", valor=pipeline)
        EtapaAcompanhamento.objects.create(**base, area="suporte", data=inicio + timedelta(days=12), resultado="realizado" if i % 3 else "pendente",
                                           observacao="Treinamento de abertura com a equipe da unidade. (exemplo)",
                                           proximo_passo="Validar o uso dos módulos em 30 dias" if i % 3 == 0 else "",
                                           responsavel="Analista de Suporte A", sobre_uso=i % 2 == 0)
        for frente, passo in (("carga", "carga_feita"), ("questionario", "configurado"), ("exames", "periodicos"), ("epi", "entregas"))[: 1 + i % 4]:
            PassoFrente.objects.create(**base, area="suporte", data=inicio + timedelta(days=15), frente=frente, passo=passo)


# ---------------------------------------------------------------- certificação (cursos.json e PDFs de modelo)
def _modelo_pdf(titulo):
    """PDF A4 de exemplo para a declaração: parágrafo com DECLARA, linha da data e assinatura (a tabela o sistema desenha)."""
    doc = pymupdf.open()
    pag = doc.new_page(width=595, height=842)
    pag.draw_rect(pymupdf.Rect(0, 0, 595, 70), color=None, fill=(0.0, 0.33, 0.55))
    pag.insert_text((40, 44), "Clínica Exemplo · Saúde e Segurança do Trabalho", fontsize=15, color=(1, 1, 1))
    pag.insert_text((190, 120), titulo, fontsize=20, color=(0.0, 0.25, 0.41))
    pag.insert_textbox(pymupdf.Rect(70, 150, 525, 240),
                       "A Clínica Exemplo SST Ltda, CNPJ 00.000.000/0001-00, DECLARA que a instituição de exemplo formou com "
                       "aproveitamento 2 (dois) colaboradores no curso de exemplo.", fontsize=11, align=pymupdf.TEXT_ALIGN_JUSTIFY)
    pag.insert_text((70, 720), f"{MARCA_DATA} 22 de dezembro de 2026", fontsize=11)
    pag.draw_line((170, 780), (425, 780), color=(0.3, 0.3, 0.3), width=0.8)
    pag.insert_text((205, 796), "Responsável técnico(a) · Clínica Exemplo", fontsize=9, color=(0.3, 0.3, 0.3))
    dados = doc.tobytes()
    doc.close()
    return dados


def _certificacao():
    cursos = store.carregar()
    texto = ("A <b>Clínica Exemplo SST Ltda</b>, CNPJ 00.000.000/0001-00, localizada na Rua Exemplo, 100, Centro, Cidade Exemplo/UF, "
             "DECLARA que {artigo} {instituicao}, formou com aproveitamento satisfatório <b>{qtd} ({qtd_extenso}) "
             "{qtd?colaborador|colaboradores}</b> no curso de <b>{curso}</b>, com carga horária de <b>{horas} ({horas_extenso}) "
             "{horas?hora|horas}.</b>")
    if not any(c["tipo"] == "coletivo" for c in cursos.values()):
        chave = store.criar_curso("NR 23 - Brigada de Incêndio (Instituições)", "coletivo")
        modelo = next(Path(LAYOUTS_DIR).glob("nr35-*.pdf"))
        store.adicionar_layout(chave, "Instrutor Exemplo A", SimpleUploadedFile("coletivo.pdf", modelo.read_bytes(), "application/pdf"))
    for chave, curso in store.carregar().items():
        if not curso["declaracoes"] and (chave == "nr35" or curso["tipo"] == "coletivo"):
            store.salvar_declaracao(chave, None, "Responsável técnico(a) A", texto, curso["titulo"], "a",
                                    SimpleUploadedFile("modelo.pdf", _modelo_pdf("DECLARAÇÃO"), "application/pdf"))
