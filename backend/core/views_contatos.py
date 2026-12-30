"""
API do cadastro de contatos das unidades (/api/contatos/...). Só a equipe interna entra; dentro dela há três níveis:
  Leitor        só Consulta (e Exportar) na tela de Contatos.
  Editor        com Inclusão ou Alteração: inclui, altera e inativa (a importação em massa é do Administrador).
  Administrador grupo "Contatos - Administrador" (ou superusuário): também importação, catálogos de união e desfazer.
Não existe DELETE: contato só se inativa. A regra de negócio está em contatos_servicos.py.
"""
from django.db.models import Q
from django.http import HttpResponse
from django.utils import timezone
from rest_framework import status as http
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from . import contatos_planilha as planilha
from . import contatos_servicos as servicos
from .acesso import ALTERACAO, EXPORTAR, GRUPO_ADMIN, GRUPO_EDITOR, INCLUSAO, TelaPermitida, permissoes_do_usuario
from .carteira import carteira_ativa, na_carteira
from .models import ImportacaoContatos, Pessoa, Vinculo
from .views import eh_equipe

ORDEM = {"leitor": 1, "editor": 2, "admin": 3}
TAMANHO_PAGINA = 25
MAX_PAGINA = 100
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def nivel_contatos(usuario):
    """'admin', 'editor', 'leitor' ou None (sem acesso)."""
    if not usuario.is_authenticated or not eh_equipe(usuario):
        return None
    if usuario.is_superuser or usuario.groups.filter(name=GRUPO_ADMIN).exists():
        return "admin"
    acoes = permissoes_do_usuario(usuario).get("contatos", [])
    return "editor" if INCLUSAO in acoes or ALTERACAO in acoes else "leitor"


class ContatosBase(APIView):
    permission_classes = [IsAuthenticated, TelaPermitida]
    tela = "contatos"
    nivel_minimo = "leitor"

    def exigir(self, minimo=None):
        nivel = nivel_contatos(self.request.user)
        if not nivel or ORDEM[nivel] < ORDEM[minimo or self.nivel_minimo]:
            raise PermissionDenied("Seu perfil não permite esta ação nos contatos")
        return nivel

    def dispatch(self, request, *args, **kwargs):
        # Erros de regra de negócio viram resposta JSON {"erro": ..., + avisos/similares/versao_atual quando houver}
        try:
            return super().dispatch(request, *args, **kwargs)
        except servicos.ErroContato as erro:
            return self.finalize_response(request, Response({"erro": erro.mensagem, **erro.extra}, status=erro.status), *args, **kwargs)

    def corpo(self):
        dados = self.request.data
        return dados if isinstance(dados, dict) else dict(dados.items())


def _vinculos(request):
    """A busca da tela, recortada pela "Minha carteira" quando ligada."""
    qs = servicos.filtrar_vinculos(_filtros(request))
    carteira = carteira_ativa(request.user)
    if carteira is None:
        return qs
    locais = Q(unidade__empresa_codigo__in=[e for e, unidades in carteira.items() if unidades is None])
    for empresa, unidades in carteira.items():
        if unidades:
            locais |= Q(unidade__empresa_codigo=empresa, unidade__codigo__in=unidades)
    return qs.filter(locais)


def _filtros(request):
    return {k: request.query_params.get(k) for k in ("q", "uniao", "empresa", "unidade", "funcao", "status", "tipo", "multiplos")}


class ContatosView(ContatosBase):
    """GET: busca paginada (uma linha por contato e unidade, como na planilha antiga). POST: inclui um contato (Editor)."""

    def get(self, request):
        nivel = self.exigir("leitor")
        qs = _vinculos(request)
        try:
            tamanho = min(max(int(request.query_params.get("tamanho", TAMANHO_PAGINA)), 1), MAX_PAGINA)
            pagina = max(int(request.query_params.get("page", 1)), 1)
        except ValueError:
            tamanho, pagina = TAMANHO_PAGINA, 1
        total = qs.count()
        linhas = qs[(pagina - 1) * tamanho: pagina * tamanho]
        return Response({"total": total, "pagina": pagina, "paginas": max((total + tamanho - 1) // tamanho, 1),
                         "nivel": nivel, "resultados": servicos.serializar_linhas(linhas)})

    def post(self, request):
        self.exigir("editor")
        dados = self.corpo()
        resultado = servicos.incluir_contato(dados, request.user, ignorar_similares=bool(dados.get("ignorar_similares")))
        pessoa = servicos.serializar_pessoas([resultado["pessoa"]])[0]
        mensagem = "Contato incluído." if resultado["pessoa_nova"] else "Este e-mail já existia: foi acrescentada mais uma unidade."
        return Response({"mensagem": mensagem, "pessoa": pessoa}, status=http.HTTP_201_CREATED)


class PessoaView(ContatosBase):
    """PATCH: altera a pessoa (vale para todos os locais). Exige `versao`; trocar o e-mail exige confirmar_troca_email."""

    def get(self, request, pessoa_id):
        self.exigir("leitor")
        pessoa = Pessoa.objects.filter(pk=pessoa_id).first()
        if not pessoa:
            raise servicos.NaoEncontrado("Contato não encontrado")
        return Response({"pessoa": servicos.serializar_pessoas([pessoa])[0], "historico": servicos.historico(pessoa.id)})

    def patch(self, request, pessoa_id):
        self.exigir("editor")
        dados = self.corpo()
        resultado = servicos.atualizar_pessoa(pessoa_id, dados, request.user,
                                              confirmar_troca_email=bool(dados.get("confirmar_troca_email")))
        return Response({"mensagem": "Contato atualizado." if resultado["alterado"] else "Nenhuma alteração foi feita.",
                         "pessoa": servicos.serializar_pessoas([resultado["pessoa"]])[0]})


class PessoaStatusView(ContatosBase):
    """POST /contatos/pessoas/<id>/inativar|reativar/ com {versao}."""
    acoes = {"post": ALTERACAO}

    def post(self, request, pessoa_id, acao):
        self.exigir("editor")
        if acao not in ("inativar", "reativar"):
            raise servicos.NaoEncontrado("Ação inválida")
        pessoa = servicos.alterar_status_pessoa(pessoa_id, acao == "reativar", request.user, self.corpo().get("versao"))
        return Response({"mensagem": "Contato reativado." if acao == "reativar" else "Contato inativado em todos os locais.",
                         "pessoa": servicos.serializar_pessoas([pessoa])[0]})


class VinculosView(ContatosBase):
    """POST /contatos/pessoas/<id>/vinculos/ {unidade_id, funcao}: liga a pessoa a mais uma unidade."""

    def post(self, request, pessoa_id):
        self.exigir("editor")
        resultado = servicos.adicionar_vinculo(pessoa_id, self.corpo(), request.user)
        return Response({"mensagem": "Unidade acrescentada.", "pessoa": servicos.serializar_pessoas([resultado["pessoa"]])[0]},
                        status=http.HTTP_201_CREATED)


class VinculoView(ContatosBase):
    """PATCH /contatos/vinculos/<id>/ {versao, funcao?, status?}. Não há DELETE: inativa-se."""

    def patch(self, request, vinculo_id):
        self.exigir("editor")
        resultado = servicos.atualizar_vinculo(vinculo_id, self.corpo(), request.user)
        return Response({"mensagem": "Vínculo atualizado." if resultado["alterado"] else "Nenhuma alteração foi feita.",
                         "pessoa": servicos.serializar_pessoas([resultado["vinculo"].pessoa])[0]})


class DesfazerView(ContatosBase):
    """POST /contatos/historico/<id>/desfazer/: restaura o valor anterior de uma alteração (Administrador)."""
    acoes = {"post": ALTERACAO}

    def post(self, request, log_id):
        self.exigir("admin")
        servicos.desfazer_alteracao(log_id, request.user)
        return Response({"mensagem": "Alteração desfeita."})


class OpcoesView(ContatosBase):
    def get(self, request):
        nivel = self.exigir("leitor")
        opcoes = servicos.opcoes()
        if carteira_ativa(request.user) is not None:  # os seletores só oferecem o que é da carteira
            opcoes["associacoes"] = [a for a in opcoes["associacoes"] if na_carteira(request.user, a["codigo"])]
            opcoes["unidades"] = [u for u in opcoes["unidades"] if na_carteira(request.user, u["empresa_codigo"], u["codigo"])]
        return Response({**opcoes, "nivel": nivel})


class CatalogoView(ContatosBase):
    """POST /contatos/catalogo/ {tipo: funcao|uniao|empresa_uniao, ...}. Função: Editor; união e ligação: Administrador."""

    def post(self, request):
        dados = self.corpo()
        tipo = dados.get("tipo")
        if tipo == "funcao":
            self.exigir("editor")
            return Response(servicos.criar_funcao(dados.get("nome")), status=http.HTTP_201_CREATED)
        self.exigir("admin")
        if tipo == "uniao":
            return Response(servicos.criar_uniao(dados.get("nome")), status=http.HTTP_201_CREATED)
        if tipo == "empresa_uniao":
            return Response(servicos.definir_uniao_da_empresa(dados.get("empresa_codigo"), dados.get("uniao_id"), request.user))
        raise servicos.ErroContato("Tipo de catálogo inválido")


def _arquivo(conteudo, nome):
    resposta = HttpResponse(conteudo, content_type=XLSX)
    resposta["Content-Disposition"] = f'attachment; filename="{nome}"'
    return resposta


class ExportarView(ContatosBase):
    """GET /contatos/exportar/ com os mesmos filtros da busca."""
    acoes = {"get": EXPORTAR}

    def get(self, request):
        self.exigir("leitor")
        qs = _vinculos(request)
        return _arquivo(planilha.gerar_exportacao(qs), f"contatos_{timezone.localdate():%Y%m%d}.xlsx")


class ModeloView(ContatosBase):
    def get(self, request):
        self.exigir("leitor")
        return _arquivo(planilha.gerar_modelo(), "modelo_importacao_contatos.xlsx")


class ImportarView(ContatosBase):
    """POST multipart {arquivo}: valida linha a linha e devolve a PRÉVIA. Nada é gravado até a confirmação (Administrador)."""

    def post(self, request):
        self.exigir("admin")
        arquivo = request.FILES.get("arquivo")
        if not arquivo:
            raise servicos.ErroContato("Envie a planilha (campo arquivo)")
        try:
            lidas = planilha.ler_arquivo(arquivo)
        except planilha.PlanilhaInvalida as erro:
            raise servicos.ErroContato(str(erro))
        analise = planilha.validar_e_prever(lidas)
        job = ImportacaoContatos.objects.create(
            nome_arquivo=arquivo.name[:255], usuario=request.user, linhas=analise["validas"], previa=analise["previa"],
            resultado={"erros": analise["erros"]}, status=ImportacaoContatos.ERRO if analise["erros"] else ImportacaoContatos.PREVIA)
        return Response({"importacao": job.id, "erros": analise["erros"], "previa": analise["previa"],
                         "pode_confirmar": not analise["erros"]}, status=http.HTTP_201_CREATED)


class ImportarConfirmarView(ContatosBase):
    """POST /contatos/importar/<id>/confirmar/ {confirmar_alto_impacto?}: grava tudo ou nada."""

    def post(self, request, importacao_id):
        self.exigir("admin")
        job = ImportacaoContatos.objects.filter(pk=importacao_id).first()
        if not job:
            raise servicos.NaoEncontrado("Importação não encontrada")
        if job.status == ImportacaoContatos.CONFIRMADA:
            raise servicos.ErroContato("Esta importação já foi confirmada")
        if job.status == ImportacaoContatos.ERRO:
            raise servicos.ErroContato("A planilha tem linhas com erro. Corrija e envie de novo.")
        if job.previa.get("alto_impacto") and not self.corpo().get("confirmar_alto_impacto"):
            raise servicos.ConfirmacaoNecessaria(
                "Esta importação altera muitos registros de uma vez", avisos=[
                    f"{job.previa['atualizar']} de {job.previa['vinculos_existentes']} vínculos existentes serão alterados "
                    f"(mais de {int(planilha.LIMITE_ALTO_IMPACTO * 100)}%). Confira a prévia antes de confirmar."])
        job.resultado = {**job.resultado, "gravado": planilha.gravar(job.linhas, request.user)}
        job.status, job.confirmado_em = ImportacaoContatos.CONFIRMADA, timezone.now()
        job.save()
        return Response({"mensagem": "Importação concluída.", "resultado": job.resultado["gravado"]})
