"""
API da Certificação Geral (certificados individuais/coletivos, declaração de curso e cadastro de cursos/layouts).

Só a equipe interna, com a tela "certificacao" liberada no perfil. Erros de preenchimento voltam como {"erro": "..."} (400), no mesmo formato do resto da API.
"""
import io
import re
import zipfile
from datetime import date

from django.http import FileResponse, Http404, HttpResponse
from rest_framework.permissions import BasePermission, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from certificacao import store
from certificacao.declaracao import TEXTO_BRIGADA, formatar_cpf, gerar_declaracao
from certificacao.gerador import LAYOUTS_DIR, gerar_certificado, mais_um_ano, padronizar_nome, parse_data
from certificacao.planilha import ler_planilha

from .acesso import ALTERACAO, EXPORTAR, TelaPermitida
from .views import eh_equipe

INSTITUICAO_PADRAO = "Instituição Exemplo de Ensino"


def erro(mensagem, status=400):
    return Response({"erro": mensagem}, status=status)


def arquivo_seguro(nome: str) -> str:
    return re.sub(r'[\\/:*?"<>|]+', "", nome).strip() or "certificado"


def baixar(conteudo: bytes, tipo: str, nome: str):
    return FileResponse(io.BytesIO(conteudo), content_type=tipo, as_attachment=True, filename=nome)


def inteiro(valor, rotulo, minimo=1, maximo=999):
    try:
        n = int(str(valor).strip())
    except ValueError:
        raise ValueError(f"{rotulo}: informe um número inteiro.")
    if not minimo <= n <= maximo:
        raise ValueError(f"{rotulo}: informe um número de {minimo} a {maximo}.")
    return n


class SoEquipe(BasePermission):
    """Perfil de cliente com a lista de telas vazia enxerga todas as telas; certificados são só da equipe interna."""

    message = "A Certificação Geral é só da equipe."

    def has_permission(self, request, view):
        return eh_equipe(request.user)


class CertificacaoBase(APIView):
    permission_classes = [IsAuthenticated, TelaPermitida, SoEquipe]
    tela = "certificacao"


class CursosView(CertificacaoBase):
    """Cursos com seus layouts (para os formulários) e os tipos aceitos; POST cadastra um curso."""

    def get(self, request):
        return Response({"cursos": store.carregar(), "tipos": store.TIPOS, "hoje": date.today().isoformat(),
                         "instituicao_padrao": INSTITUICAO_PADRAO, "texto_exemplo": TEXTO_BRIGADA})

    def post(self, request):
        titulo = str(request.data.get("titulo", "")).strip()
        if not titulo:
            return erro("Informe o nome do curso.")
        try:
            chave = store.criar_curso(titulo, str(request.data.get("tipo", "padrao")))
        except ValueError as e:
            return erro(str(e))
        return Response({"chave": chave}, status=201)


class CursoView(CertificacaoBase):
    def patch(self, request, chave):
        titulo = str(request.data.get("titulo", "")).strip()
        if not titulo:
            return erro("Informe o nome do curso.")
        try:
            store.editar_curso(chave, titulo, str(request.data.get("tipo", "")))
        except KeyError:
            raise Http404
        except ValueError as e:
            return erro(str(e))
        return Response({"ok": True})

    def delete(self, request, chave):
        store.excluir_curso(chave)
        return Response({"ok": True})


class LayoutsView(CertificacaoBase):
    def post(self, request, chave):
        arquivo = request.FILES.get("arquivo")
        if not arquivo:
            return erro("Selecione o arquivo do layout.")
        try:
            store.adicionar_layout(chave, str(request.data.get("nome", "")).strip() or "Layout", arquivo)
        except KeyError:
            raise Http404
        except ValueError as e:
            return erro(str(e))
        return Response({"ok": True}, status=201)


class LayoutView(CertificacaoBase):
    def delete(self, request, chave, lid):
        try:
            store.excluir_layout(chave, lid)
        except KeyError:
            raise Http404
        return Response({"ok": True})


class LayoutPreviaView(CertificacaoBase):
    """Miniatura (PNG) da primeira página do layout."""

    def get(self, request, chave, lid):
        import pymupdf
        curso = store.carregar().get(chave)
        lay = next((x for x in (curso or {}).get("layouts", []) if x["id"] == lid), None)
        if not lay or not (LAYOUTS_DIR / lay["arquivo"]).exists():
            raise Http404
        with pymupdf.open(LAYOUTS_DIR / lay["arquivo"]) as doc:
            png = doc[0].get_pixmap(dpi=40).tobytes("png")
        resposta = HttpResponse(png, content_type="image/png")
        resposta["Cache-Control"] = "private, max-age=300"
        return resposta


def _modelo_declaracao(chave, did):
    curso = store.carregar().get(chave) or {}
    modelo = next((d for d in curso.get("declaracoes", []) if d["id"] == did), None)
    if not modelo:
        raise Http404
    return modelo


class DeclaracoesView(CertificacaoBase):
    """Cria um modelo de declaração do curso (PDF + texto). Um curso pode ter vários, um por assinatura."""

    def post(self, request, chave):
        return salvar_modelo_declaracao(request, chave, None)


class DeclaracaoModeloView(CertificacaoBase):
    """POST (multipart) altera o modelo; DELETE remove."""
    acoes = {"post": ALTERACAO}

    def post(self, request, chave, did):
        return salvar_modelo_declaracao(request, chave, did)

    def delete(self, request, chave, did):
        try:
            store.excluir_declaracao(chave, did)
        except KeyError:
            raise Http404
        return Response({"ok": True})


def salvar_modelo_declaracao(request, chave, did):
    try:
        novo = store.salvar_declaracao(chave, did, str(request.data.get("nome", "")), str(request.data.get("texto", "")),
                                       str(request.data.get("nome_curso", "")), str(request.data.get("artigo", "o")),
                                       request.FILES.get("arquivo"))
    except KeyError:
        raise Http404
    except ValueError as e:
        return erro(str(e))
    return Response(novo, status=200 if did else 201)


class DeclaracaoPreviaView(CertificacaoBase):
    """Miniatura (PNG) do modelo de declaração."""

    def get(self, request, chave, did):
        import pymupdf
        modelo = _modelo_declaracao(chave, did)
        if not (LAYOUTS_DIR / modelo["arquivo"]).exists():
            raise Http404
        with pymupdf.open(LAYOUTS_DIR / modelo["arquivo"]) as doc:
            png = doc[0].get_pixmap(dpi=40).tobytes("png")
        resposta = HttpResponse(png, content_type="image/png")
        resposta["Cache-Control"] = "private, max-age=300"
        return resposta


class EmitirCertificadoView(CertificacaoBase):
    """Um PDF (uma pessoa) ou um ZIP de PDFs (planilha). Modo coletivo = instituições no lugar de pessoas."""
    acoes = {"post": EXPORTAR}

    def post(self, request):
        cursos = store.carregar()
        chave = request.data.get("curso")
        if chave not in cursos:
            return erro("Curso inválido.")
        form = lambda campo: str(request.data.get(campo, "") or "").strip()  # noqa: E731
        form_fin, form_val, form_curso = form("data_finalizacao"), form("data_validade"), form("nome_curso")
        form_local, form_horas, layout_id = form("local"), form("horas"), form("layout")

        try:
            planilha = request.FILES.get("planilha")
            linhas = ler_planilha(planilha) if planilha else [{"nome": form("nome")}]
            linhas = [x for x in linhas if x.get("nome", "").strip()]
            if not linhas:
                return erro("Informe um nome ou carregue uma planilha.")
            pdfs = []
            for x in linhas:
                try:
                    pdfs.append(self.gerar(x, chave, cursos, layout_id, form_fin, form_val, form_curso, form_local, form_horas))
                except ValueError as e:
                    if x.get("linha"):
                        raise ValueError(f"Linha {x['linha']} da planilha ({x['nome']}): {e}") from e
                    raise
        except ValueError as e:
            return erro(str(e))

        if len(pdfs) == 1:
            return baixar(pdfs[0][1], "application/pdf", f"{arquivo_seguro(pdfs[0][0])}.pdf")
        buf = io.BytesIO()
        usados = set()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            for nome, pdf in pdfs:
                base = arquivo_seguro(nome)
                final, n = base, 1
                while final.lower() in usados:  # nomes diferentes que viram o mesmo nome de arquivo
                    n += 1
                    final = f"{base} ({n})"
                usados.add(final.lower())
                z.writestr(f"{final}.pdf", pdf)
        return baixar(buf.getvalue(), "application/zip", "certificados.zip")

    @staticmethod
    def gerar(linha, chave, cursos, layout_id, form_fin, form_val, form_curso, form_local, form_horas):
        curso_txt = linha.get("curso") or form_curso
        c_chave, c = chave, cursos[chave]
        # coluna "Curso" que bate com um curso cadastrado usa o layout daquele curso
        for k, v in cursos.items():
            if curso_txt and curso_txt.lower() in (v["titulo"].lower(), k):
                c_chave, c, curso_txt = k, v, v["titulo"]
        if not c["layouts"]:
            raise ValueError(f"O curso “{c['titulo']}” não tem layout vinculado.")
        lay = next((x for x in c["layouts"] if x["id"] == layout_id and c_chave == chave), c["layouts"][0])
        fin = linha.get("fin") or form_fin
        if not fin:
            raise ValueError(f"Informe a data de finalização ({linha['nome']}).")
        fin = parse_data(fin)
        val = linha.get("val") or form_val
        val = parse_data(val) if val else mais_um_ano(fin)
        local = linha.get("local") or form_local
        if c["tipo"] == "incendio" and not local:
            raise ValueError(f"Informe o local ({linha['nome']}).")
        # Coletivo: obrigatória (o gerador avisa se faltar). Individual: se informada (coluna "Carga horária" da planilha
        # ou campo da tela), vale no lugar da que vem impressa no layout; sem ela, fica a do layout.
        texto_horas = linha.get("horas") or form_horas
        horas = inteiro(texto_horas, "Carga horária") if texto_horas else None
        # instituições (coletivo) mantêm a grafia informada; pessoas são padronizadas
        nome = linha["nome"] if c["tipo"] == "coletivo" else padronizar_nome(linha["nome"])
        return nome, gerar_certificado(LAYOUTS_DIR / lay["arquivo"], c["tipo"], nome, curso_txt or c["titulo"],
                                       fin, val, local, horas)


class EmitirDeclaracaoView(CertificacaoBase):
    """Declaração de curso, no modelo do curso escolhido: colaboradores digitados ou vindos de planilha (Nome e CPF)."""
    acoes = {"post": EXPORTAR}

    def post(self, request):
        try:
            chave = request.data.get("curso")
            curso = store.carregar().get(chave)
            modelos = (curso or {}).get("declaracoes") or []
            if not modelos:
                return erro("Escolha um curso que tenha modelo de declaração.")
            modelo = next((d for d in modelos if d["id"] == request.data.get("modelo")), modelos[0])
            planilha = request.FILES.get("planilha")
            if planilha:
                pares = [(x["nome"], x.get("cpf", "")) for x in ler_planilha(planilha, unicos=False)]
            else:
                pares = list(zip(request.data.getlist("nome"), request.data.getlist("cpf")))
            pessoas = [(padronizar_nome(n.strip()), formatar_cpf(c)) for n, c in pares if n.strip()]
            if not pessoas:
                return erro("Informe ao menos um colaborador ou carregue uma planilha.")
            inicio = parse_data(request.data.get("data_inicio", ""))
            fim = parse_data(request.data["data_fim"]) if request.data.get("data_fim") else inicio
            if fim < inicio:
                return erro("A data final é anterior à data da realização.")
            emissao = parse_data(request.data.get("data_emissao") or date.today().isoformat())
            horas = inteiro(request.data.get("horas", ""), "Carga horária")
            artigo = str(request.data.get("artigo") or modelo.get("artigo") or "o")
            if artigo not in ("o", "a"):
                return erro("Artigo da instituição: escolha “o” ou “a”.")
            nome_curso = (str(request.data.get("nome_curso", "")).strip() or modelo.get("nome_curso") or curso["titulo"])
            pdf = gerar_declaracao(
                modelo, pessoas, str(request.data.get("instituicao", "")).strip() or INSTITUICAO_PADRAO,
                artigo, nome_curso, inicio, fim, horas, emissao)
        except ValueError as e:
            return erro(str(e))
        return baixar(pdf, "application/pdf", f"Declaração - {arquivo_seguro(nome_curso)}.pdf")
