"""
Acesso ao SOC pelo navegador, para os relatórios que não têm Exporta Dados.

Regra: o robô NUNCA resolve a verificação por imagem (captcha). Se ela aparecer, ele
para e avisa, para uma pessoa entrar à mão nesse mesmo Chrome.
"""
import os
import socket
import subprocess
import time
from pathlib import Path

URL_SOC = "https://sistema.soc.com.br/WebSoc/"
PORTA_DEPURACAO = 9222
CAMINHO_CHROME = os.getenv("ROBO_CHROME", "/usr/bin/google-chrome")
PERFIL_CHROME = Path(os.getenv("ROBO_PERFIL_CHROME", "~/.central-adocao/chrome-perfil")).expanduser()


class RoboErro(Exception):
    """Falha do robô que precisa de atenção de uma pessoa."""


class CaptchaNecessario(RoboErro):
    """O SOC pediu a verificação por imagem - uma pessoa precisa entrar à mão."""


class LoginRecusado(RoboErro):
    """O SOC recusou login, senha ou ID."""


def chrome_aberto():
    try:
        with socket.create_connection(("127.0.0.1", PORTA_DEPURACAO), timeout=1):
            return True
    except OSError:
        return False


def abrir_chrome(timeout=30):
    """Abre o Chrome com o perfil salvo. A porta de depuração só escuta na própria máquina."""
    if chrome_aberto():
        return
    if not Path(CAMINHO_CHROME).exists():
        raise RoboErro(f"Google Chrome não encontrado em {CAMINHO_CHROME}")
    PERFIL_CHROME.mkdir(parents=True, exist_ok=True)
    subprocess.Popen(
        [
            CAMINHO_CHROME,
            f"--remote-debugging-port={PORTA_DEPURACAO}",
            "--remote-debugging-address=127.0.0.1",
            f"--user-data-dir={PERFIL_CHROME}",
            "--password-store=basic",
            "--no-first-run",
            "--no-default-browser-check",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    limite = time.monotonic() + timeout
    while not chrome_aberto():
        if time.monotonic() > limite:
            raise RoboErro(f"O Chrome não abriu a porta {PORTA_DEPURACAO} em {timeout}s")
        time.sleep(0.2)


def fechar_chrome_do_robo(timeout=20):
    """Fecha só o Chrome do perfil do robô (o Chrome da usuária, em outro perfil, não é tocado)."""
    # "--" antes do padrão: ele começa com "--" e o pkill o tomaria por opção
    subprocess.run(["pkill", "-f", "--", f"--user-data-dir={PERFIL_CHROME}"], check=False)
    limite = time.monotonic() + timeout
    while chrome_aberto() and time.monotonic() < limite:
        time.sleep(0.5)
    if chrome_aberto():
        subprocess.run(["pkill", "-9", "-f", "--", f"--user-data-dir={PERFIL_CHROME}"], check=False)
        time.sleep(2)


def conectar(playwright, timeout=60000):
    """
    Conecta no Chrome do robô. Um Chrome que ficou aberto de uma rodada anterior pode estar travado: a porta
    responde, mas a conexão nunca termina. Nesse caso fecha esse Chrome,
    abre outro e tenta de novo uma vez.
    """
    endereco = f"http://127.0.0.1:{PORTA_DEPURACAO}"
    try:
        navegador = playwright.chromium.connect_over_cdp(endereco, timeout=timeout)
    except Exception:
        fechar_chrome_do_robo()
        abrir_chrome()
        navegador = playwright.chromium.connect_over_cdp(endereco, timeout=timeout)
    contexto = navegador.contexts[0]
    return contexto.pages[0] if contexto.pages else contexto.new_page()


class Aba:
    """
    A aba do robô. Repassa tudo para a página atual; quando o Chrome cai ou é fechado pelo vigia, reiniciar() abre
    outro e troca a página por baixo, e a leitura continua de onde estava.
    """

    MAXIMO_DE_REINICIOS = 5  # cada Chrome novo entra no SOC outra vez: insistir demais pode pedir captcha

    def __init__(self, playwright):
        self._playwright = playwright
        self.reinicios = 0
        self.pagina = conectar(playwright)

    def __getattr__(self, nome):
        return getattr(self.pagina, nome)

    def nova_aba(self):
        """Outra aba no MESMO Chrome: a sessão do SOC continua, então não pede login (nem captcha) de novo."""
        nova = self.pagina.context.new_page()
        try:
            self.pagina.close()
        except Exception:
            pass
        self.pagina = nova

    def reiniciar(self):
        if self.reinicios >= self.MAXIMO_DE_REINICIOS:
            raise RoboErro(f"O Chrome caiu mais de {self.MAXIMO_DE_REINICIOS} vezes nesta rodada: o robô parou de tentar")
        self.reinicios += 1
        fechar_chrome_do_robo()
        abrir_chrome()
        self.pagina = conectar(self._playwright)


def credenciais():
    login = os.getenv("SOC_LOGIN", "").strip()
    senha = os.getenv("SOC_SENHA", "").strip()
    id_usuario = os.getenv("SOC_ID", "").strip()
    if not (login and senha and id_usuario):
        raise RoboErro("Preencha SOC_LOGIN, SOC_SENHA e SOC_ID no backend/.env")
    return login, senha, id_usuario


def ja_logado(pagina):
    return pagina.get_by_role("searchbox", name="Nome ou código da tela").is_visible()


def captcha_na_tela(pagina):
    """
    O SOC usa o reCAPTCHA do Google: o desafio de imagens abre num iframe "bframe".
    Só detecta - o robô nunca tenta resolver.
    """
    desafio = pagina.locator('iframe[src*="recaptcha"][src*="bframe"], iframe[title*="desafio" i][src*="recaptcha"]')
    return any(desafio.nth(i).is_visible() for i in range(desafio.count()))


def fazer_login(pagina, espera_segundos=40):
    """
    Entra no SOC com o usuário do robô. Se a sessão ainda estiver aberta, não faz nada
    (abrir a página de login de novo derrubaria a sessão e pediria outro captcha).
    Levanta CaptchaNecessario se o SOC pedir a verificação por imagem.
    """
    if pagina.url.startswith(URL_SOC) and "nosession" not in pagina.url and ja_logado(pagina):
        fechar_aviso_inicial(pagina)
        return
    pagina.goto(URL_SOC)
    pagina.wait_for_load_state("domcontentloaded")
    if ja_logado(pagina):
        fechar_aviso_inicial(pagina)
        return

    # A tela de login do SOC reage às teclas digitadas
    login, senha, id_usuario = credenciais()
    campo_usuario = pagina.locator("#usu")
    campo_usuario.clear()
    campo_usuario.press_sequentially(login, delay=50)
    campo_senha = pagina.locator("#senha")
    campo_senha.clear()
    campo_senha.press_sequentially(senha, delay=50)
    # O teclado do ID muda a ordem dos números a cada acesso: cada botão é achado pelo número escrito nele
    for digito in id_usuario:
        pagina.locator(f'#pteclado input[type="button"][value="{digito}"]').click()
        pagina.wait_for_timeout(200)
    pagina.locator("#bt_entrar").click()

    limite = time.monotonic() + espera_segundos
    while time.monotonic() < limite:
        if ja_logado(pagina):
            fechar_aviso_inicial(pagina)
            return
        if captcha_na_tela(pagina):
            raise CaptchaNecessario(
                "O SOC pediu a verificação por imagem. Resolva à mão no Chrome do robô "
                "(ele fica aberto), termine o login e rode o robô de novo.")
        if pagina.locator("#usu").is_visible() and pagina.get_by_text("inválid", exact=False).is_visible():
            raise LoginRecusado("O SOC recusou o login. Confira SOC_LOGIN, SOC_SENHA e SOC_ID no backend/.env")
        pagina.wait_for_timeout(500)
    raise RoboErro(f"O login não terminou em {espera_segundos}s (a página não chegou na tela inicial)")


BOTOES_DO_AVISO = ("Entendi", "Fechar", "OK", "Ok", "Ciente")


def fechar_aviso_inicial(pagina):
    """
    Avisos que o SOC mostra depois do login (novidades, propaganda da SOC Store...), com "Não exibir este
    aviso novamente" e um botão "Entendi". Marcar a caixa só não fecha: o aviso ficava por cima da tela
    (09/10/2026). Procura em todos os quadros da página, marca a caixa e clica no botão.
    """
    for quadro in pagina.frames:
        try:
            caixa = quadro.get_by_text("Não exibir este aviso", exact=False).first
            if not caixa.is_visible():
                continue
            caixa.click(timeout=3000)
            for nome in BOTOES_DO_AVISO:
                botao = quadro.get_by_role("button", name=nome, exact=True).first
                if botao.is_visible():
                    botao.click(timeout=3000)
                    break
            else:
                pagina.keyboard.press("Escape")
            pagina.wait_for_timeout(500)
        except Exception:
            continue  # aviso é só um incômodo: nunca derruba o robô


class TelaNaoPermitida(RoboErro):
    pass


# Trava de segurança: o robô só abre estas telas do SOC. Tela nova: liberar o acesso no SOC e incluir aqui.
TELAS_PERMITIDAS = {
    1239: "Documentos recebidos (atestados do app)",
    1066: "Saldo atual do estoque",
    1063: "Movimentação do estoque",
    348: "Vacinação",
    1626: "Questionário digital",
    271: "Pedido de processamento (download dos relatórios)",
}


def abrir_tela(pagina, numero):
    """Abre uma tela do SOC pelo número, pela busca do menu (ex.: 1239). Só as de TELAS_PERMITIDAS."""
    if int(numero) not in TELAS_PERMITIDAS:
        raise TelaNaoPermitida(f"Tela {numero} fora da lista de telas permitidas ao robô "
                               f"({', '.join(str(t) for t in sorted(TELAS_PERMITIDAS))})")
    try:
        return _abrir_tela(pagina, numero)
    except Exception:
        # Se a tela não abriu, tenta voltar à página inicial e abrir de novo
        try:
            pagina.keyboard.press("Escape")
            pagina.goto(URL_SOC, wait_until="domcontentloaded", timeout=60000)
            pagina.wait_for_timeout(3000)
        except Exception:
            pass
        return _abrir_tela(pagina, numero)


def _abrir_tela(pagina, numero):
    # Aviso do SOC (novidades/propaganda) pode surgir no meio da sessão e cobrir o menu
    fechar_aviso_inicial(pagina)
    # Uma janela que ficou aberta (fundo .modal-overlay) intercepta o clique no menu
    if pagina.locator(".modal-overlay").first.is_visible():
        pagina.keyboard.press("Escape")
        pagina.wait_for_timeout(500)
    # O botão do menu (≡) não é mais um "link" para o Playwright (17/11/2026), e a caixa de busca fica dentro do
    # menu lateral: fechado, ela está fora da tela (x negativo). Lê a posição direto na página, sem esperar, e
    # só abre o menu se ele estiver fechado (clicar de novo fecharia).
    fora_da_tela = pagina.evaluate(
        "() => { const c = document.getElementById('ipt-text-busca-programa-menu'); "
        "return !c || c.getBoundingClientRect().x < 0; }")
    if fora_da_tela:
        pagina.locator("header a.menu-icon").first.click(timeout=10000)
        pagina.wait_for_timeout(500)
    pagina.get_by_role("searchbox", name="Nome ou código da tela").fill(str(numero))
    resultado = pagina.locator("#lista-resultados-busca-menu a").first
    try:
        resultado.wait_for(state="visible", timeout=15000)
    except Exception:
        pagina.keyboard.press("Escape")
        empresa = pagina.locator("#div-empresa-corrente sup").first.inner_text().strip()
        raise RoboErro(f"A tela {numero} não aparece no menu na empresa {empresa} (o usuário do robô tem acesso a ela?)")
    resultado.click()
    return pagina.frame_locator('iframe[name="socframe"]')
