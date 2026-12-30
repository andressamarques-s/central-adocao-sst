"""
API das telas Relatório de presença em treinamentos e Painel de presença (planilha do Suporte). Só a equipe, e só quem tiver a tela
liberada no acesso. Os filtros chegam na query (GET) ou no corpo (POST):
uniao, campos (a|b), unidades (a|b), treinamentos (a|b), profissionais (a|b), inicio, fim (AAAA-MM-DD), busca.
O envio de e-mail leva CPF no anexo: além da tela, vale o "Pode enviar e-mails" do cadastro da pessoa (core/acesso.py).
"""
import logging

from django.http import HttpResponse
from django.utils.http import content_disposition_header
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import BasePermission, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from . import envio_conciliacao, envio_convocacao, presenca, presenca_excel
from .acesso import ALTERACAO, CONSULTA, ENVIAR_EMAIL, EXPORTAR, TelaPermitida, telas_do_usuario
from .models import EnvioPresenca, FiltroPresenca
from .views_homologacao import SoEquipe

logger = logging.getLogger(__name__)
TELAS = {"presenca_relatorio", "presenca_painel"}
CHAVES_DO_FILTRO = ("uniao", "campos", "unidades", "treinamentos", "profissionais", "inicio", "fim", "busca")
MAXIMO_DE_FILTROS_SALVOS = 50


class AlgumaTelaDePresenca(BasePermission):
    def has_permission(self, request, view):
        return bool(TELAS & set(telas_do_usuario(request.user)))


def filtros_do_pedido(request):
    """Os filtros da query (GET) ou do corpo (POST), só as chaves conhecidas."""
    fonte = request.data if request.method == "POST" and isinstance(request.data, dict) else None
    saida = {}
    for chave in CHAVES_DO_FILTRO:
        if fonte is not None:
            valor = fonte.get(chave)
        else:
            valor = request.query_params.get(chave)
        if valor not in (None, "", []):
            saida[chave] = valor
    return saida


TAMANHO_MAXIMO_DOS_ANEXOS = 20 * 1024 * 1024   # a maioria das caixas recusa e-mail acima de ~25 MB


class Base(APIView):
    permission_classes = [IsAuthenticated, SoEquipe, TelaPermitida]


class OpcoesView(APIView):
    """Listas dos filtros e o que a pessoa pode fazer (o site só mostra o botão do que ela pode)."""
    permission_classes = [IsAuthenticated, SoEquipe, AlgumaTelaDePresenca]

    def get(self, request):
        return Response({**presenca.opcoes(), "remetentes": envio_conciliacao.remetentes(request.user),
                         "copia_padrao": presenca.COPIA_PADRAO})


class PainelView(Base):
    tela = "presenca_painel"

    def get(self, request):
        try:
            pagina = max(int(request.query_params.get("pagina") or 1), 1)
        except ValueError:
            pagina = 1
        filtros = filtros_do_pedido(request)
        filtros.update({c: request.query_params[c] for c in presenca.CHAVES_DA_SELECAO if request.query_params.get(c)})   # cliques nos gráficos
        return Response(presenca.painel(filtros, pagina, tudo=request.query_params.get("tudo") == "1"))


class SemTreinamentoExcelView(Base):
    """Excel do indicador "Unidades sem treinamento": a lista inteira das unidades, o resumo por campo e os filtros da tela
    (inclusive o que foi clicado nos gráficos). Não leva nome de pessoa nem CPF: quem vê o Painel (Consulta) pode baixar."""
    tela = "presenca_painel"

    def get(self, request):
        filtros = filtros_do_pedido(request)
        filtros.update({c: request.query_params[c] for c in presenca.CHAVES_DA_SELECAO if request.query_params.get(c)})
        dados, inicio, fim = presenca.relatorio_sem_treinamento(filtros)
        if not dados["esperadas"]:
            return Response({"erro": "Nenhuma unidade da lista para estes filtros."}, status=status.HTTP_404_NOT_FOUND)
        conteudo = presenca_excel.gerar_excel_sem_treinamento(dados, dados["escopo"], dados["periodo"], presenca.ultima_leitura())
        resposta = HttpResponse(conteudo, content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        resposta["Content-Disposition"] = content_disposition_header(
            True, presenca.nome_do_arquivo({}, inicio, fim, "xlsx", prefixo="Unidades sem treinamento"))
        return resposta


class SemTreinamentoHtmlView(Base):
    """A prévia do relatório "Unidades sem treinamento" (a mesma página que o Chrome imprime no PDF). Mesmos filtros do PDF."""
    tela = "presenca_painel"

    def get(self, request):
        filtros = filtros_do_pedido(request)
        filtros.update({c: request.query_params[c] for c in presenca.CHAVES_DA_SELECAO if request.query_params.get(c)})
        dados, _inicio, _fim = presenca.relatorio_sem_treinamento(filtros)
        if not dados["esperadas"]:
            return Response({"erro": "Nenhuma unidade da lista para estes filtros."}, status=status.HTTP_404_NOT_FOUND)
        return HttpResponse(presenca.renderizar_html_sem_treinamento(dados))


class SemTreinamentoPdfView(Base):
    """PDF do indicador "Unidades sem treinamento" (A4 paisagem, mesmo visual do relatório de presença): resumo, quantidade por
    campo e a lista das unidades. Segue os filtros da tela e o que foi clicado nos gráficos. Sem nome de pessoa nem CPF."""
    tela = "presenca_painel"

    def get(self, request):
        filtros = filtros_do_pedido(request)
        filtros.update({c: request.query_params[c] for c in presenca.CHAVES_DA_SELECAO if request.query_params.get(c)})
        dados, inicio, fim = presenca.relatorio_sem_treinamento(filtros)
        if not dados["esperadas"]:
            return Response({"erro": "Nenhuma unidade da lista para estes filtros."}, status=status.HTTP_404_NOT_FOUND)
        resposta = HttpResponse(presenca.gerar_pdf_sem_treinamento(dados), content_type="application/pdf")
        resposta["Content-Disposition"] = content_disposition_header(
            True, presenca.nome_do_arquivo({}, inicio, fim, "pdf", prefixo="Unidades sem treinamento"))
        return resposta


class SincronizarView(Base):
    """Botão "Sincronizar dados" do Painel: relê a aba da planilha agora (a mesma rotina do comando sincronizar_presenca).
    Pede Alteração na tela, porque grava no banco da Central e chama o Google."""
    tela = "presenca_painel"
    acoes = {"post": ALTERACAO}

    def post(self, request):
        try:
            resultado = presenca.sincronizar()
        except presenca.SincronizacaoEmAndamento as erro:
            return Response({"erro": str(erro)}, status=status.HTTP_409_CONFLICT)
        except presenca.FalhaNaSincronizacao as erro:
            return Response({"erro": str(erro)}, status=status.HTTP_502_BAD_GATEWAY)
        except Exception:
            logger.exception("Falha inesperada ao sincronizar a presença em treinamento")
            return Response({"erro": "Não consegui ler a planilha agora. O motivo ficou gravado nas execuções da sincronização "
                                     "(módulo Presença em treinamento). Tente de novo em instantes."}, status=status.HTTP_502_BAD_GATEWAY)
        return Response({**resultado, "atualizado_em": presenca.ultima_leitura()})


class RelatorioHtmlView(Base):
    """O relatório em HTML (a prévia da tela); é o mesmo documento que o Chrome imprime."""
    tela = "presenca_relatorio"

    def get(self, request):
        return HttpResponse(presenca.renderizar_html(presenca.dados_do_relatorio(filtros_do_pedido(request))))


class RelatorioPdfView(Base):
    """PDF do relatório. Com ?todos=1, um ZIP com um PDF por campo (cada um só com os dados do próprio campo)."""
    tela = "presenca_relatorio"
    acoes = {"get": EXPORTAR}

    def get(self, request):
        filtros = filtros_do_pedido(request)
        inicio, fim = presenca.periodo_efetivo(filtros)
        if request.query_params.get("todos") == "1":
            conteudo, quantos = presenca.zip_de_todos_os_campos(filtros)
            if not quantos:
                return Response({"erro": "Nenhum campo com registros para estes filtros."}, status=status.HTTP_404_NOT_FOUND)
            resposta = HttpResponse(conteudo, content_type="application/zip")
            resposta["Content-Disposition"] = content_disposition_header(
                True, presenca.nome_do_arquivo({"sigla": "por campo"}, inicio, fim, "zip", prefixo="Relatórios"))
            return resposta
        dados = presenca.dados_do_relatorio(filtros)
        if not dados["registros"]:
            return Response({"erro": "Nenhum registro para estes filtros."}, status=status.HTTP_404_NOT_FOUND)
        resposta = HttpResponse(presenca.gerar_pdf(dados), content_type="application/pdf")
        resposta["Content-Disposition"] = content_disposition_header(True, presenca.nome_do_arquivo(dados, inicio, fim))
        return resposta


class EmailView(Base):
    """
    GET ?campos=AY1&inicio=&fim=: o e-mail padrão já preenchido (destinatários do cadastro do campo, cópia, assunto, texto, anexo).
    Sem campo escolhido ("Todos"): o relatório de todos os campos vai para presenca.DESTINO_TODOS, com presenca.COPIA_TODOS em cópia.
    POST {campo, inicio, fim, remetente, para, copia, assunto, corpo, teste_para?}: o servidor refaz o PDF só com os dados daquele
    campo (ninguém recebe nome e CPF de outro campo) e envia pela caixa do remetente, que precisa ter chave. Fica registrado.
    """
    tela = "presenca_relatorio"

    def acao_necessaria(self, request):
        return ENVIAR_EMAIL if request.method == "POST" else CONSULTA

    def get(self, request):
        filtros = filtros_do_pedido(request)
        campos = presenca._lista(filtros.get("campos"))
        if len(campos) > 1:
            return Response({"erro": "Escolha um campo, ou deixe em Todos, para enviar o e-mail."}, status=status.HTTP_400_BAD_REQUEST)
        todos = not campos   # "Todos": um relatório só, para a equipe responsável
        sigla = presenca.SIGLA_TODOS if todos else campos[0].upper()
        filtros = {**filtros, "campos": [] if todos else [sigla]}
        inicio, fim = presenca.periodo_efetivo(filtros)
        assunto, corpo = presenca.texto_do_email(sigla, inicio, fim)
        cadastro = {} if todos else next((c for c in presenca.opcoes()["campos"] if c["sigla"] == sigla), {})
        dados = presenca.dados_do_relatorio(filtros)
        anexo = presenca.nome_do_arquivo(dados, inicio, fim)
        if todos:   # um PDF por campo no mesmo e-mail
            quantos = len(presenca.campos_do_email_todos(filtros))
            anexo = f"{quantos} PDFs, um para cada campo"
        return Response({"campo": sigla, "para": presenca.DESTINO_TODOS if todos else cadastro.get("emails", ""),
                         "copia": presenca.COPIA_TODOS if todos else presenca.COPIA_PADRAO, "assunto": assunto,
                         "corpo": corpo, "anexo": anexo,
                         "registros": len(dados["registros"]), "remetentes": envio_conciliacao.remetentes(request.user),
                         "meu_email": (request.user.email or "").strip()})

    def post(self, request):
        d = request.data
        filtros = {k: d.get(k) for k in CHAVES_DO_FILTRO if d.get(k) not in (None, "", [])}
        sigla = str(d.get("campo") or "").strip().upper()
        try:
            if not sigla:
                raise ValueError("Escolha o campo")
            assunto, corpo = (d.get("assunto") or "").strip(), (d.get("corpo") or "").strip()
            if not assunto or not corpo:
                raise ValueError("Preencha o assunto e o texto do e-mail")
            teste = envio_convocacao.ler_destinatarios(d.get("teste_para")) if d.get("teste_para") else None
            para = teste or envio_convocacao.ler_destinatarios(d.get("para"))
            copia = [] if teste or not (d.get("copia") or "").strip() else envio_convocacao.ler_destinatarios(d.get("copia"))
        except ValueError as erro:
            return Response({"erro": str(erro)}, status=status.HTTP_400_BAD_REQUEST)
        remetente = (d.get("remetente") or "").strip()
        acesso = envio_conciliacao.acesso_do_remetente(remetente)
        if not acesso:
            return Response({"erro": f"O endereço {remetente or '(vazio)'} não tem chave de envio. Escolha uma caixa com chave."},
                            status=status.HTTP_503_SERVICE_UNAVAILABLE)
        if sigla == presenca.SIGLA_TODOS:
            filtros.pop("campos", None)   # todos os campos (a união e os demais filtros da tela continuam valendo)
        else:
            filtros["campos"] = [sigla]
        dados = presenca.dados_do_relatorio(filtros)
        if not dados["registros"]:
            return Response({"erro": "Nenhum registro deste campo para os filtros escolhidos."}, status=status.HTTP_400_BAD_REQUEST)
        inicio, fim = presenca.periodo_efetivo(filtros)
        envio = EnvioPresenca(campo=sigla, inicio=inicio, fim=fim, remetente=remetente, destinatarios=", ".join(para),
                              copia=", ".join(copia), assunto=assunto, corpo=corpo, registros=len(dados["registros"]),
                              teste=bool(teste), enviado_por=request.user)
        try:
            # "Todos": um PDF por campo no mesmo e-mail (cada arquivo só com os dados do seu campo); um campo: um PDF só
            arquivos = (presenca.pdfs_por_campo(filtros) if sigla == presenca.SIGLA_TODOS
                        else [(presenca.nome_do_arquivo(dados, inicio, fim), presenca.gerar_pdf(dados), len(dados["registros"]))])
            if sum(len(pdf) for _, pdf, _ in arquivos) > TAMANHO_MAXIMO_DOS_ANEXOS:
                raise ValueError("Os PDFs juntos passam do limite de tamanho do e-mail. Filtre por união ou por período e envie em partes.")
            from django.core.mail import EmailMessage
            mensagem = EmailMessage(subject=assunto, body=corpo, from_email=remetente, to=para, cc=copia or None)
            for nome, pdf, _ in arquivos:
                mensagem.attach(nome, pdf, "application/pdf")
            mensagem.send(using=acesso)
            envio.sucesso = True
        except Exception as erro:  # o histórico guarda a falha; quem enviou vê a mensagem
            envio.erro = str(erro)[:1000]
        envio.save()
        if not envio.sucesso:
            return Response({"erro": f"Não consegui enviar: {envio.erro}"}, status=status.HTTP_502_BAD_GATEWAY)
        return Response({"enviado": True, "para": para, "teste": bool(teste), "registros": envio.registros}, status=status.HTTP_201_CREATED)


class FiltrosSalvosView(Base):
    """Filtros salvos da própria pessoa: GET lista, POST {nome, filtros} salva (mesmo nome = atualiza), DELETE ?nome= exclui."""
    tela = "presenca_relatorio"
    # Filtro salvo é só da pessoa e não mexe em dado de ninguém: quem consulta a tela também salva e exclui os seus
    acoes = {"get": CONSULTA, "post": CONSULTA, "delete": CONSULTA}

    def get(self, request):
        return Response([{"nome": f.nome, "filtros": f.filtros} for f in FiltroPresenca.objects.filter(usuario=request.user)])

    def post(self, request):
        nome = " ".join(str(request.data.get("nome") or "").split())[:80]
        filtros = request.data.get("filtros")
        if not nome or not isinstance(filtros, dict):
            return Response({"erro": "Dê um nome ao filtro."}, status=status.HTTP_400_BAD_REQUEST)
        if (not FiltroPresenca.objects.filter(usuario=request.user, nome=nome).exists()
                and FiltroPresenca.objects.filter(usuario=request.user).count() >= MAXIMO_DE_FILTROS_SALVOS):
            return Response({"erro": f"No máximo {MAXIMO_DE_FILTROS_SALVOS} filtros salvos."}, status=status.HTTP_400_BAD_REQUEST)
        limpos = {k: v for k, v in filtros.items() if k in CHAVES_DO_FILTRO and k != "busca"}
        FiltroPresenca.objects.update_or_create(usuario=request.user, nome=nome, defaults={"filtros": limpos})
        return Response({"nome": nome, "filtros": limpos}, status=status.HTTP_201_CREATED)

    def delete(self, request):
        apagados, _ = FiltroPresenca.objects.filter(usuario=request.user, nome=request.query_params.get("nome") or "").delete()
        return Response(status=status.HTTP_204_NO_CONTENT if apagados else status.HTTP_404_NOT_FOUND)
