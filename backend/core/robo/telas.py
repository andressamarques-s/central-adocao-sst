"""
Passo a passo de cada tela usada pelo robô. Mapeado em 30/09/2026 no Chrome do robô.
O robô só abre as telas de TELAS_PERMITIDAS (navegador.py): 1239, 1066, 1063, 348, 1626 e 271.
"""
import json
import re
import time
import zipfile
from pathlib import Path

from django.conf import settings

from .controle import sinal
from .navegador import URL_SOC, CaptchaNecessario, LoginRecusado, RoboErro, abrir_tela, fazer_login, ja_logado

QUADRO = 'iframe[name="socframe"]'
COLUNAS_VACINA_FORA = ("011", "012", "015")  # CPF, Matrícula, Observações: nem chegam a ser baixados
PRAZO_DA_ABA = 15000  # ms para a aba responder antes de ser considerada caída


def quadro_soc(pagina):
    return next(f for f in pagina.frames if f.name == "socframe")


def sessao_encerrada(pagina):
    """
    O SOC derruba a sessão ("Sequência de Operações Inválidas", página nosession) se a empresa do
    navegador e a do servidor ficarem diferentes - por exemplo, uma troca de empresa por cima de outra.
    """
    return "nosession" in pagina.url


def garantir_sessao(pagina):
    """A sessão do SOC dura ~1 hora ou pode ser encerrada: entra de novo (sem captcha, pelo perfil salvo)."""
    if sessao_encerrada(pagina) or not ja_logado(pagina):
        fazer_login(pagina)


def recuperar(pagina):
    """
    Depois de um erro, a tela pode ficar com a busca de empresa aberta por cima do menu e todos
    os cliques seguintes falham. Fecha o que estiver aberto e recarrega a página.
    Com o Chrome caído, abre outro antes.
    """
    reabrir_se_caiu(pagina)
    try:
        # Aviso de erro do próprio SOC (ex.: "Houve um erro ao carregar a barra de busca de empresa")
        confirmar = pagina.get_by_role("button", name="Confirmar")
        if confirmar.first.is_visible():
            confirmar.first.click(timeout=3000)
        pagina.keyboard.press("Escape")
        if not sessao_encerrada(pagina):  # na página nosession, recarregar não adianta: é preciso entrar de novo
            if "Internal Server Error" in pagina.locator("body").inner_text(timeout=3000):
                # Recarregar repete o erro 500: volta para a página inicial (a sessão continua)
                pagina.goto(URL_SOC, wait_until="domcontentloaded")
            else:
                pagina.reload(wait_until="domcontentloaded")
            pagina.wait_for_timeout(2000)
    except Exception:
        pass
    # A verificação da sessão também pode travar com o SOC lento (já interrompeu a leitura dos questionários
    # de várias empresas de uma vez). Tenta de novo pela página inicial; se ainda falhar, segue: o erro fica na empresa
    # que vier, não no relatório inteiro. Captcha continua parando tudo.
    for tentativa in range(2):
        try:
            garantir_sessao(pagina)
            return
        except CaptchaNecessario:
            raise
        except Exception:
            if tentativa == 0:
                try:
                    pagina.goto(URL_SOC, wait_until="domcontentloaded", timeout=60000)
                    pagina.wait_for_timeout(3000)
                except Exception:
                    pass


def aba_responde(pagina):
    """Pergunta com prazo: numa aba caída ou presa, evaluate() pode não voltar nunca."""
    try:
        pagina.locator(":root").get_attribute("lang", timeout=PRAZO_DA_ABA)
        return True
    except Exception:
        return False


def reabrir_se_caiu(pagina):
    """
    A aba do Chrome pode cair ("Target crashed", 22/10 e 08/12/2026). Uma aba caída não volta com reload.
    Primeiro tenta outra aba no mesmo Chrome (18/12/2026): a sessão do SOC continua e não há login novo, que é o que
    pede captcha. Só se isso falhar fecha o Chrome, abre outro (navegador.Aba) e entra de novo no SOC.
    Aba que responde é devolvida como está.
    """
    if aba_responde(pagina):
        return pagina
    try:
        pagina.nova_aba()
        pagina.goto(URL_SOC, wait_until="domcontentloaded", timeout=60000)
        pagina.wait_for_timeout(3000)
        if aba_responde(pagina):
            garantir_sessao(pagina)  # só entra de novo se a sessão tiver caído
            sinal()
            return pagina
    except (CaptchaNecessario, LoginRecusado):
        raise
    except Exception:
        pass
    pagina.reiniciar()
    sinal()
    fazer_login(pagina)
    return pagina


def pedido_da_tela(pagina):
    """Número do pedido de processamento mostrado depois de gerar (mensagem ou página de confirmação)."""
    for _ in range(20):
        textos = [pagina.locator("body").inner_text()]
        try:
            textos.append(quadro_soc(pagina).locator("body").inner_text())
        except Exception:
            pass
        for texto in textos:
            achado = re.search(r"(?:cód\.|Pedido:)\s*(\d{6,})", texto)
            if achado:
                return achado.group(1)
        pagina.wait_for_timeout(500)
    raise RoboErro("O SOC não mostrou o número do pedido depois de gerar o relatório")


# ----------------------------------------------------------------- 1239 - Documentos Recebidos

def empresas_da_1239(pagina):
    """Empresas que o usuário do robô enxerga no relatório (não existe opção "Todas")."""
    # Numa empresa cliente a lista vem vazia: lê sempre a partir da empresa principal
    trocar_empresa(pagina, settings.SOC_EMPRESA_CONTA)
    tela = abrir_tela(pagina, 1239)
    tela.get_by_role("button", name="Relatório").click()
    tela.locator("#lista-empresas-relatorio li[data-valor]").first.wait_for(state="attached", timeout=30000)
    empresas = quadro_soc(pagina).evaluate(
        "() => [...document.querySelectorAll('#lista-empresas-relatorio li[data-valor]')].map(li => li.dataset.valor)")
    if not empresas:
        raise RoboErro("A lista de empresas da tela 1239 veio vazia")
    return empresas


def gerar_atestados(pagina, empresa, inicio, fim):
    """Gera o XLS da 1239 para uma empresa e devolve o número do pedido."""
    # Na 1239 a empresa é escolhida dentro do relatório, e a tela só aparece no menu da empresa principal
    trocar_empresa(pagina, settings.SOC_EMPRESA_CONTA)
    tela = abrir_tela(pagina, 1239)
    tela.get_by_role("button", name="Relatório").click()
    pagina.wait_for_timeout(1500)
    # A lista do campo Empresa não traz todas as empresas de início: só aparecem ao digitar o código
    campo = tela.locator("#ipt-text-campo-lista-empresas-relatorio")
    campo.click()
    # O campo guarda a empresa da geração anterior: apaga tudo antes de digitar o código
    campo.press("Control+A")
    campo.press("Backspace")
    campo.press_sequentially(str(empresa), delay=50)
    opcao = tela.locator(f'#lista-empresas-relatorio li[data-valor="{empresa}"]')
    try:
        opcao.wait_for(state="visible", timeout=10000)
    except Exception:
        pagina.keyboard.press("Escape")
        raise RoboErro(f"A empresa {empresa} não está na lista do relatório da 1239 (o usuário do robô tem acesso a ela?)")
    opcao.click()
    # O calendário do período fica aberto por cima dos outros campos se for clicado: usa o próprio componente
    quadro_soc(pagina).evaluate(
        """([a, b]) => { const c = document.getElementById('ipt-datepicker-periodo')._flatpickr;
                         c.setDate([a, b], true, 'd/m/Y'); c.close(); }""",
        [inicio.strftime("%d/%m/%Y"), fim.strftime("%d/%m/%Y")])
    tela.locator("#ipt-text-campo-lista-status").click()
    tela.get_by_text("Selecionar Todos").click()
    tela.get_by_role("button", name="Gerar documento").click()
    tela.get_by_text("Gerar Arquivo XLS").click()
    return pedido_da_tela(pagina)


# ----------------------------------------------------------------- 1066 - Saldo Atual do Estoque

def gerar_estoque(pagina):
    # A 1066 usa a empresa do topo: só na empresa principal aparece "Todas"
    trocar_empresa(pagina, settings.SOC_EMPRESA_CONTA)
    tela = abrir_tela(pagina, 1066)
    campo_empresa = tela.locator("#inputNomeEmpresa")
    campo_empresa.wait_for(state="visible", timeout=30000)  # a tela demora a carregar depois da troca de empresa
    if campo_empresa.input_value() != "Todas":
        raise RoboErro("Na tela 1066 a empresa não está como 'Todas'")
    tela.locator("#checkImprimirSaldoEpis").check()
    tela.locator("#checkImprimirSaldoMedicamentos").check()
    tela.locator("#email").fill("")  # sem isso o relatório também iria por e-mail
    tela.locator("a[href=\"javascript:doAcao('excel');\"]").click()
    return pedido_da_tela(pagina)


# ----------------------------------------------------------------- 1063 - Movimentação do Estoque

# Acima disso a tela pode estar cortando a lista: a busca é refeita mês a mês
LIMITE_LINHAS_1063 = 400


def buscar_movimentacoes(pagina, tipo, inicio, fim):
    """
    Lançamentos de estoque (EPI ou MEDICAMENTO) da empresa do topo no período. A empresa precisa
    ser uma cliente: na principal o campo Empresa vem vazio e o SOC recusa a busca. Cada linha da
    tabela traz um JSON completo no atributo data-json.
    """
    tela = abrir_tela(pagina, 1063)
    tela.locator("#inputDataInicio").wait_for(state="visible", timeout=30000)
    pagina.wait_for_timeout(1500)
    tela.locator(f'input[name="movimentacao.tipoItemEstoque"][value="{tipo}"]').check()
    pagina.wait_for_timeout(1500)  # trocar o tipo recarrega o formulário
    if not tela.locator("#inputNomeEmpresa").input_value().strip():
        raise RoboErro("Na tela 1063 o campo Empresa veio vazio (a empresa do topo precisa ser uma cliente)")
    tela.locator("#inputDataInicio").fill(inicio.strftime("%d/%m/%Y"))
    tela.locator("#inputDataFim").fill(fim.strftime("%d/%m/%Y"))
    tela.locator('a[href="javascript:procurarMovimentacao()"]').click()
    # O resultado chega na mesma tela; espera a tabela ou o fim do carregamento
    try:
        tela.locator("#listaMovimentacoes").wait_for(state="attached", timeout=15000)  # sem lançamentos a tabela não aparece
    except Exception:
        pass
    pagina.wait_for_timeout(1500)
    return [json.loads(texto) for texto in quadro_soc(pagina).evaluate(
        "() => [...document.querySelectorAll('#listaMovimentacoes tr.registroItem')].map(tr => tr.getAttribute('data-json'))")
        if texto]


# ----------------------------------------------------------------- 348 - Vacinação

def trocar_empresa(pagina, empresa):
    """A 348 usa a empresa selecionada no topo do SOC."""
    sinal()
    garantir_sessao(pagina)
    atual = pagina.locator("#div-empresa-corrente sup").first.inner_text().strip()
    if atual == str(empresa):
        return
    if str(empresa) == str(settings.SOC_EMPRESA_CONTA):
        # A empresa principal não aparece na busca do topo (ela só lista clientes): volta pelo botão
        # "Voltar para Empresa Principal" do próprio SOC, que às vezes fica escondido na barra
        voltar_principal = pagina.locator("#icone-voltar-empresa-principal")
        if voltar_principal.is_visible():
            voltar_principal.click()
        else:
            pagina.evaluate("() => document.getElementById('icone-voltar-empresa-principal').click()")
    else:
        busca = pagina.locator("#ipt-txt-barra-busca-empresa")
        if not busca.is_visible():
            # Na principal aparece "Buscar empresa"; numa cliente, só a área clicável com o nome da empresa
            for abridor in ("span.aviso-buscar", "#div-campo-clicavel-busca", "#div-empresa-corrente"):
                alvo = pagina.locator(abridor).first
                if alvo.is_visible():
                    alvo.click()
                    break
        busca.wait_for(state="visible", timeout=10000)
        busca.fill("")
        busca.press_sequentially(str(empresa), delay=50)
        busca.press("Enter")
        # A lista mistura empresas recentes com o resultado: o item certo é o que tem o código exato
        codigo_exato = pagina.locator("span.codigo-empresa", has_text=re.compile(rf"^\s*{re.escape(str(empresa))}\s*$"))
        # Só o item visível: a mesma empresa pode estar também na lista escondida de "pesquisas recentes"
        resultado = pagina.locator("#div-recente-favoritos-resultado li.collection-item", has=codigo_exato).filter(visible=True).first
        for tentativa in range(3):
            try:
                resultado.wait_for(state="visible", timeout=15000 if tentativa == 0 else 5000)
                resultado.click(timeout=5000)  # a lista se redesenha quando o resultado chega: tenta de novo
                break
            except Exception:
                if tentativa == 2:
                    pagina.keyboard.press("Escape")
                    raise RoboErro(f"A empresa {empresa} não apareceu na busca do topo (o usuário do robô tem acesso a ela?)")
                pagina.wait_for_timeout(1000)
    # A troca recarrega a página e às vezes passa de 10 s: confere até 20 s antes de desistir
    for _ in range(40):
        pagina.wait_for_timeout(500)
        if sessao_encerrada(pagina):
            raise RoboErro(f"O SOC encerrou a sessão ao trocar para a empresa {empresa} (o robô entra de novo)")
        try:
            if pagina.locator("#div-empresa-corrente sup").first.inner_text(timeout=2000).strip() == str(empresa):
                pagina.wait_for_timeout(1000)  # deixa a página terminar de carregar depois da troca
                return
        except Exception:
            continue  # página no meio do recarregamento
    pagina.keyboard.press("Escape")
    raise RoboErro(f"Não foi possível trocar para a empresa {empresa}")


def gerar_vacinacao(pagina, empresa):
    """Listagem de Vacinação (Excel) com todo o histórico. Devolve (pedido, vacinas oferecidas pela tela)."""
    trocar_empresa(pagina, empresa)
    tela = abrir_tela(pagina, 348)
    tela.locator("#classificacaoCampanha").wait_for(state="visible", timeout=30000)
    tela.locator("#classificacaoCampanha").select_option(label="Listagem de Vacinação(Excel)")
    pagina.wait_for_timeout(1000)
    # O período filtra a PRÓXIMA dose: uma janela bem larga traz o histórico inteiro
    tela.locator("#dataInicial").fill("01/01/2000")
    tela.locator("#dataFinal").fill("31/12/2035")
    tela.locator("a[href='javascript:todos();']").click()
    tela.locator("#email").fill("")
    vacinas = quadro_soc(pagina).evaluate(
        """(fora) => {
            const sel = document.getElementById('colunasSelecionadas');
            [...sel.options].filter(o => fora.includes(o.value)).forEach(o => o.remove());
            return [...document.getElementById('codigoVacina').options].map(o => o.value + ' ' + o.text.trim());
        }""", list(COLUNAS_VACINA_FORA))
    tela.locator("a[href=\"javascript:doAcao('excel');\"]").click()
    return pedido_da_tela(pagina), vacinas


# ----------------------------------------------------------------- 1626 - Questionário Digital

def listar_questionarios(pagina, empresa):
    """Código, nome e datas de todos os questionários da empresa (clica em "Carregar mais..." até o fim)."""
    trocar_empresa(pagina, empresa)
    tela = abrir_tela(pagina, 1626)
    tela.locator("#ipt-txt-busca-questionario").wait_for(state="visible", timeout=30000)
    try:
        # o "Carregar mais..." só aparece depois das primeiras linhas: sem esperar, a lista parava em 10
        tela.locator("tbody tr").first.wait_for(state="visible", timeout=20000)
    except Exception:
        return []  # empresa sem questionários
    pagina.wait_for_timeout(1000)
    carregar_mais = tela.locator("#btn-carregar-mais")
    for _ in range(100):  # 10 por vez; 100 cliques = 1.000 questionários, muito acima do que existe
        if not carregar_mais.is_visible():
            break
        sinal()
        linhas_antes = tela.locator("tbody tr").count()
        carregar_mais.scroll_into_view_if_needed()
        carregar_mais.click()
        for _ in range(20):
            pagina.wait_for_timeout(500)
            if tela.locator("tbody tr").count() > linhas_antes:
                break
        else:
            break
    return quadro_soc(pagina).evaluate("""() => [...document.querySelectorAll('tbody tr')].map(tr => {
        const td = [...tr.querySelectorAll('td')].map(c => c.innerText.trim());
        const datas = (td[2] || '').match(/\\d{2}\\/\\d{2}\\/\\d{4}/g) || [];
        return {codigo: td[0], nome: (td[1] || '').replace(/\\s+/g, ' '), data_inicio: datas[0] || '', data_fim: datas[1] || ''};
    }).filter(q => /^\\d+$/.test(q.codigo))""")


def detalhar_questionario(pagina, codigo):
    """
    Abre o questionário (busca pelo código), lê anônimo e personalização e os totais do
    "Monitorar respostas" (menu ⋮). A empresa do topo já precisa ser a do questionário.
    """
    sinal()
    tela = abrir_tela(pagina, 1626)
    tela.locator("#ipt-txt-busca-questionario").wait_for(state="visible", timeout=30000)
    # Se o tipo de busca for escolhido antes de a lista inicial carregar, o SOC volta o combo para
    # "Nome" e busca o código como nome ("Nenhum resultado"). Espera a lista e confere o filtro aplicado.
    tela.locator("tbody tr").first.wait_for(state="visible", timeout=20000)
    pagina.wait_for_timeout(1000)
    filtro_codigo = tela.get_by_text(re.compile(rf"C[óo]digo:\s*{re.escape(str(codigo))}\s*$"))
    for tentativa in range(3):
        tela.locator("#cmb-opcoes-busca-questionario").select_option("1")  # 1 = Código
        tela.locator("#ipt-txt-busca-questionario").fill(str(codigo))
        tela.locator("#btn-buscar-questionario").click()
        try:
            filtro_codigo.first.wait_for(state="visible", timeout=5000)
            break
        except Exception:
            if tentativa == 2:
                raise RoboErro(f"A busca do questionário {codigo} não ficou filtrada por código")
            pagina.wait_for_timeout(1500)
    linha = tela.locator("tbody tr", has=tela.locator("td", has_text=re.compile(rf"^\s*{re.escape(str(codigo))}\s*$")))
    linha.first.wait_for(state="visible", timeout=20000)
    linha.first.locator("td").nth(1).click()

    menu = tela.locator("#btn-menu-contexto-cad565")
    menu.wait_for(state="visible", timeout=30000)
    # O nome da personalização chega depois do resto: lido cedo demais, a linha seguinte
    # (o botão "Configurar link") era gravada como modelo
    for _ in range(10):
        texto = quadro_soc(pagina).evaluate("() => document.body.innerText")
        modelo = re.search(r"Dados da personaliza[çc][ãa]o\s*\n\s*Personaliza[çc][ãa]o\s*\n\s*([^\n]+)", texto)
        if modelo and modelo.group(1).strip() != "Configurar link":
            break
        pagina.wait_for_timeout(500)
    else:
        modelo = None
    anonimo = re.search(r"An[ôo]nimo\s*\n\s*(Sim|Não|Nao)", texto)

    # Público do questionário ("Configurar link"): todos os funcionários ou unidade/setor/cargo escolhidos
    todos = re.search(r"Todos os funcion[áa]rios da empresa\s*\n\s*(Sim|Não|Nao)", texto)
    publico = quadro_soc(pagina).evaluate("""() => {
        for (const tabela of document.querySelectorAll('table')) {
            const linhas = [...tabela.querySelectorAll('tr')];
            if (!linhas.length) continue;
            const cabecalho = [...linhas[0].querySelectorAll('th, td')].map(c => c.innerText.trim().toUpperCase());
            if (cabecalho[0] !== 'UNIDADE' || !cabecalho.includes('SETOR')) continue;
            return linhas.slice(1).map(tr => [...tr.querySelectorAll('td')].map(td => td.innerText.trim()))
                .filter(c => c.length >= 3 && c[0]).map(c => ({unidade: c[0], setor: c[1], cargo: c[2]}));
        }
        return null;
    }""")

    detalhe = {
        "anonimo": (anonimo.group(1) == "Sim") if anonimo else None,
        "modelo": re.sub(r"\s*Padrão SOC\s*$", "", modelo.group(1)).strip() if modelo else "",
        "todos_funcionarios": (todos.group(1) == "Sim") if todos else None,
        "publico_alvo": publico or [],
    }

    menu.click()
    monitorar = tela.get_by_text("Monitorar respostas", exact=False).first
    try:
        monitorar.wait_for(state="visible", timeout=12000)  # com 5 s um questionário em andamento já virou "previsto"
    except Exception:
        # Questionário ainda não iniciado: o SOC não oferece "Monitorar respostas"
        pagina.keyboard.press("Escape")
        return {**detalhe, "previsto": True, "links_gerados": None, "links_respondidos": None, "links_pendentes": None}
    monitorar.click()
    janela = tela.locator("#modal-monitorar-respostas")
    # Sem nenhum link gerado, a janela mostra "Sem resultado" no lugar dos cartões com os números
    janela.locator(".card-numero-links").first.or_(janela.get_by_text("Sem resultado")).first.wait_for(state="visible", timeout=30000)
    if not janela.locator(".card-numero-links").first.is_visible():
        janela.locator(".modal-close").click()
        return {**detalhe, "previsto": False, "links_gerados": 0, "links_respondidos": 0, "links_pendentes": 0}
    pagina.wait_for_timeout(1000)  # os números chegam depois do cartão
    totais = quadro_soc(pagina).evaluate("""() => Object.fromEntries(
        [...document.querySelectorAll('#modal-monitorar-respostas .card-numero-links')]
            .map(c => [c.querySelector('.div-titulo-card').innerText.trim().toLowerCase(),
                       c.querySelector('.div-numero-links').innerText.trim()]))""")
    janela.locator(".modal-close").click()

    def total(trecho):
        valor = next((v for k, v in totais.items() if trecho in k), "")
        return int(valor) if valor.isdigit() else None

    return {**detalhe, "previsto": False,
            "links_gerados": total("gerados"), "links_respondidos": total("respondidos"), "links_pendentes": total("pendentes")}


# ----------------------------------------------------------------- 271 - Pedido de Processamento

def situacoes_dos_pedidos(pagina, pedidos, espera_maxima=1800):
    """
    Abre a 271 uma vez só e espera todos os pedidos do robô saírem de "processando".
    Devolve {pedido: "download" | "sem resultado" | "pendente"}. Assim só os pedidos com
    arquivo são baixados - a maioria das empresas volta "Sem Resultado".
    """
    # A 271 não aparece no menu de algumas empresas (ex.: a 574617, inativa): abre sempre na principal
    trocar_empresa(pagina, settings.SOC_EMPRESA_CONTA)
    tela = abrir_tela(pagina, 271)
    pagina.wait_for_timeout(2000)
    inicio = time.monotonic()
    while True:
        situacoes = quadro_soc(pagina).evaluate(
            """(pedidos) => Object.fromEntries(pedidos.map(p => {
                const linha = document.getElementById('linha-pedido-' + p);
                if (!linha) return [p, 'ausente'];
                const download = document.getElementById(p + '-download');
                if (download && !download.hidden && download.offsetParent !== null) return [p, 'download'];
                const texto = (linha.querySelector('td.situacao') || linha).innerText.toLowerCase();
                return [p, texto.includes('sem resultado') ? 'sem resultado' : 'pendente'];
            }))""", list(pedidos))
        pendentes = [p for p, s in situacoes.items() if s in ("pendente", "ausente")]
        if not pendentes or time.monotonic() - inicio > espera_maxima:
            return situacoes
        sinal()  # esperar o SOC processar não é travamento
        pagina.wait_for_timeout(15000)
        tela.locator("a[href=\"javascript:doAcao('browse');\"]").click()
        pagina.wait_for_timeout(3000)


def baixar_da_271(pagina, pedido, pasta):
    """Baixa um pedido já pronto, com a 271 aberta (sem reabrir a tela para cada pedido)."""
    tela = pagina.frame_locator(QUADRO)
    with pagina.expect_download(timeout=120000) as baixando:
        tela.locator(f'[id="{pedido}-download"] a.download-vault').click()
    pasta = Path(pasta)
    pasta.mkdir(parents=True, exist_ok=True)
    arquivo = pasta / baixando.value.suggested_filename
    baixando.value.save_as(arquivo)
    if zipfile.is_zipfile(arquivo) and arquivo.suffix.lower() == ".zip":
        with zipfile.ZipFile(arquivo) as z:
            nome = z.namelist()[0]
            z.extract(nome, pasta)
        arquivo.unlink()
        return pasta / nome
    return arquivo

def baixar_pedido(pagina, pedido, pasta, espera_maxima=900):
    """Espera o pedido ficar pronto na 271, baixa o .zip e devolve a planilha de dentro."""
    trocar_empresa(pagina, settings.SOC_EMPRESA_CONTA)
    tela = abrir_tela(pagina, 271)
    pagina.wait_for_timeout(2000)
    link = tela.locator(f'[id="{pedido}-download"] a.download-vault')
    inicio = time.monotonic()
    while not link.is_visible():
        linha = tela.locator(f'[id="linha-pedido-{pedido}"] td.situacao')
        if linha.count() and "sem resultado" in linha.inner_text().lower():
            return None
        if time.monotonic() - inicio > espera_maxima:
            raise RoboErro(f"O pedido {pedido} não ficou pronto em {espera_maxima // 60} minutos")
        sinal()
        pagina.wait_for_timeout(10000)
        tela.locator("a[href=\"javascript:doAcao('browse');\"]").click()
        pagina.wait_for_timeout(2000)

    with pagina.expect_download(timeout=120000) as baixando:
        link.click()
    pasta = Path(pasta)
    pasta.mkdir(parents=True, exist_ok=True)
    arquivo = pasta / baixando.value.suggested_filename
    baixando.value.save_as(arquivo)
    if zipfile.is_zipfile(arquivo) and arquivo.suffix.lower() == ".zip":
        with zipfile.ZipFile(arquivo) as z:
            nome = z.namelist()[0]
            z.extract(nome, pasta)
        arquivo.unlink()
        return pasta / nome
    return arquivo
