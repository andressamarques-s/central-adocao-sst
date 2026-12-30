"""
PDF do relatório de adoção: o mesmo HTML da tela, impresso pelo Google Chrome (Playwright), em A4 em pé.
Um Chrome próprio e efêmero (sem perfil, sem SOC) - nada a ver com o Chrome do robô.
Rodapé e número de página são do próprio Chrome, então valem para qualquer tamanho de relatório.
"""
from html import escape
from pathlib import Path

from .relatorio import renderizar_relatorio, rotulo_rodape
from .robo.navegador import CAMINHO_CHROME

RODAPE = """<div style="width:100%; margin:0 12mm; display:flex; justify-content:space-between; font-family:Arial, sans-serif;
font-size:8px; color:#8193a6; border-top:1px solid #dfe6ee; padding-top:3px">
<span>ID-SST 027 · Rev. 01 · {rotulo}</span><span>Emitido em {emitido} · página <span class="pageNumber"></span> de <span class="totalPages"></span></span>
</div>"""


def gerar_pdf_relatorio(dados):
    from playwright.sync_api import sync_playwright

    html = renderizar_relatorio(dados, para_pdf=True)
    executavel = CAMINHO_CHROME if Path(CAMINHO_CHROME).exists() else None
    with sync_playwright() as p:
        navegador = p.chromium.launch(executable_path=executavel, headless=True)
        try:
            pagina = navegador.new_page()
            # Logo e fonte vão embutidos no HTML: nada é baixado da internet
            pagina.set_content(html, wait_until="load")
            pagina.evaluate("document.fonts.ready.then(() => true)")
            return pagina.pdf(
                format="A4", print_background=True, display_header_footer=True,
                header_template="<span></span>",
                footer_template=RODAPE.format(rotulo=escape(rotulo_rodape(dados)), emitido=dados["emissao"].strftime("%d/%m/%Y")),
                margin={"top": "12mm", "bottom": "16mm", "left": "12mm", "right": "12mm"},
            )
        finally:
            navegador.close()
