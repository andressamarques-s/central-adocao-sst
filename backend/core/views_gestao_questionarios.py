"""
API do acompanhamento na tela Questionários: o que a equipe anota sobre cada questionário. Só a equipe, e só quem
tiver o acompanhamento liberado no acesso. Os dados do SOC (nome, datas, respostas) vêm do robô e são só leitura.
"""
from datetime import date
from pathlib import Path

from django.core.exceptions import ValidationError
from django.db import transaction
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status
from rest_framework.response import Response

from .models import AcompanhamentoQuestionario, AlteracaoQuestionario, AnexoQuestionario, Questionario, RegistroQuestionario
from .questionarios import painel_questionarios
from .views import _escopo, ler_periodo
from .views_homologacao import EXTENSOES, MAXIMO_DE_ANEXOS, TAMANHO_MAXIMO, Base, Erro, nome_de, texto

# nome usado na tela: nome do campo no banco
CAMPOS = {
    "prorrogado": "prorrogado",
    "reenvio": "data_reenvio",
    "acompanhado": "acompanhado",
    "responsavelCampo": "responsavel_campo",
    "contatoCampo": "contato_campo",
    "responsavelUnidade": "responsavel_unidade",
    "validacao": "validacao",
    "reaplicacao": "reaplicacao",
    "status": "status",
    "plano": "plano",
    "prioridade": "prioridade",
    "motivo": "motivo",
    "proximaAcao": "proxima_acao",
    "prazo": "prazo",
}


# Como cada campo aparece no histórico de alterações
ROTULOS = {
    "prorrogado": "Prorrogado", "data_reenvio": "Data de reenvio", "acompanhado": "Acompanhamento do suporte",
    "responsavel_campo": "Responsável do campo", "contato_campo": "Contato do responsável",
    "responsavel_unidade": "Responsável da unidade", "validacao": "Questionário correto?",
    "reaplicacao": "Precisa de reaplicação?", "status": "Status do processo", "plano": "Plano de ação",
    "prioridade": "Prioridade", "motivo": "Motivo", "proxima_acao": "Próxima ação", "prazo": "Prazo",
}
SIM_NAO = {"prorrogado": ("Sim", "Não"), "acompanhado": ("Acompanhado", "Não acompanhado")}


def valor_na_tela(campo, valor):
    """O valor como a pessoa lê: Sim/Não, data dd/mm/aaaa, rótulo da prioridade; em branco vira texto vazio."""
    if valor is None or valor == "":
        return ""
    if campo in SIM_NAO:
        return SIM_NAO[campo][0 if valor else 1]
    if isinstance(valor, date):
        return valor.strftime("%d/%m/%Y")
    if campo == "prioridade":
        return dict(AcompanhamentoQuestionario.PRIORIDADES).get(valor, valor)
    return str(valor)


def alteracao_da_tela(a):
    quando = timezone.localtime(a.criado_em)
    return {"id": a.id, "campo": ROTULOS.get(a.campo, a.campo), "antes": a.antes, "depois": a.depois, "autor": a.autor,
            "data": quando.date(), "hora": quando.strftime("%H:%M")}


def alteracoes_de(acompanhamento):
    return [alteracao_da_tela(x) for x in acompanhamento.alteracoes.all()]


def campos_da_equipe(acompanhamento):
    """Os campos com os nomes que a tela usa; em branco (None) vira texto vazio."""
    campos = {}
    for na_tela, no_banco in CAMPOS.items():
        valor = getattr(acompanhamento, no_banco)
        campos[na_tela] = "" if valor is None else valor
    return campos


def gravar_alteracoes(acompanhamento, novos, usuario):
    """Grava os campos e, para cada um que mudou de verdade, uma linha no histórico com quem mudou (pelo login)."""
    mudou = {campo: (getattr(acompanhamento, campo), valor) for campo, valor in novos.items()
             if getattr(acompanhamento, campo) != valor}
    if not mudou and acompanhamento.pk:
        return
    for campo, (_, valor) in mudou.items():
        setattr(acompanhamento, campo, valor)
    acompanhamento.atualizado_por = usuario
    acompanhamento.save()
    AlteracaoQuestionario.objects.bulk_create(
        AlteracaoQuestionario(acompanhamento=acompanhamento, campo=campo, antes=valor_na_tela(campo, antes),
                              depois=valor_na_tela(campo, depois), autor=nome_de(usuario), usuario=usuario)
        for campo, (antes, depois) in mudou.items())


def registro_da_tela(r):
    return {"id": r.id, "tipo": r.tipo, "data": r.data, "com": r.com, "resumo": r.resumo, "autor": r.autor,
            "editado": bool(r.editado_em), "anexos": [{"id": a.id, "nome": a.nome} for a in r.anexos.all()]}


class GestaoQuestionariosView(Base):
    """A lista: ?empresa= (opcional) &inicio= &fim= (sem datas, os últimos 12 meses)."""
    tela = "gestao_questionarios"

    def get(self, request):
        try:
            inicio, fim = ler_periodo(request)
        except ValueError as erro:
            raise Erro(str(erro))
        empresas, restricoes, _ = _escopo(request)  # já respeita a Minha carteira
        linhas = painel_questionarios(empresas, inicio, fim, restricoes)["questionarios"]
        anotados = AcompanhamentoQuestionario.objects.filter(
            empresa_codigo__in={l["empresa_codigo"] for l in linhas}).prefetch_related("registros__anexos", "alteracoes")
        salvos = {(a.empresa_codigo, a.codigo): a for a in anotados}

        resposta = []
        for l in linhas:
            a = salvos.get((l["empresa_codigo"], l["codigo"]))
            historico = [registro_da_tela(r) for r in a.registros.all() if not r.cancelado_em] if a else []
            resposta.append({
                "empresaCodigo": l["empresa_codigo"], "codigo": l["codigo"], "empresa": l["empresa"], "nome": l["nome"],
                "modelo": l["modelo"], "publico": l["publico"], "situacao": l["situacao"], "inicio": l["inicio"],
                "fim": l["fim"], "enviados": l["gerados"], "respondidos": l["respondidos"],
                **campos_da_equipe(a or AcompanhamentoQuestionario()),  # sem anotação: tudo em branco
                "historico": historico,
                "alteracoes": [alteracao_da_tela(x) for x in a.alteracoes.all()] if a else [],
            })
        return Response(resposta)


class GestaoQuestionarioView(Base):
    """Salva os detalhes de um questionário (só os campos enviados)."""
    tela = "gestao_questionarios"

    def put(self, request, empresa, codigo):
        get_object_or_404(Questionario, empresa_codigo=empresa, codigo=codigo)
        a = (AcompanhamentoQuestionario.objects.filter(empresa_codigo=empresa, codigo=codigo).first()
             or AcompanhamentoQuestionario(empresa_codigo=empresa, codigo=codigo))
        novos = {}
        for na_tela, no_banco in CAMPOS.items():
            if na_tela not in request.data:
                continue
            valor = request.data[na_tela]
            if no_banco in ("prorrogado", "acompanhado"):
                valor = None if valor in ("", None) else valor is True
            elif no_banco in ("data_reenvio", "prazo"):
                valor = valor or None
            elif valor is None:
                valor = ""
            novos[no_banco] = valor
        conferir = AcompanhamentoQuestionario(empresa_codigo=empresa, codigo=codigo,
                                              **{**{c: getattr(a, c) for c in CAMPOS.values()}, **novos})
        try:
            conferir.full_clean(validate_unique=False, validate_constraints=False)  # a única regra é a do par empresa+código
        except ValidationError as erro:
            raise Erro("Confira o preenchimento de: " + ", ".join(erro.message_dict))
        for campo in ("data_reenvio", "prazo"):  # o full_clean converte o texto da data
            if campo in novos:
                novos[campo] = getattr(conferir, campo)
        with transaction.atomic():
            gravar_alteracoes(a, novos, request.user)
        return Response({**campos_da_equipe(a), "alteracoes": alteracoes_de(a)})



# ---------- Histórico de contatos e anexos ----------

ANEXOS_ACEITOS = EXTENSOES | {".webp"}


def data_pedida(valor, mensagem):
    try:
        return date.fromisoformat(str(valor or ""))
    except ValueError:
        raise Erro(mensagem)


def campos_do_registro(dados):
    tipo = dados.get("tipo")
    if tipo not in dict(RegistroQuestionario.TIPOS):
        raise Erro("Escolha o tipo do registro.")
    dia = data_pedida(dados.get("data"), "Informe a data.")
    if dia > timezone.localdate():
        raise Erro("A data não pode ser no futuro.")
    return {"tipo": tipo, "data": dia, "com": texto(dados, "com", 150),
            "resumo": texto(dados, "resumo", 2000, "Escreva o resumo.")}


def proxima_acao_pedida(dados):
    """Próxima ação e prazo são opcionais no registro: em branco, o que já estava anotado continua."""
    campos = {}
    acao = texto(dados, "proximaAcao", 2000)
    if acao:
        campos["proxima_acao"] = acao
    if dados.get("prazo"):
        campos["prazo"] = data_pedida(dados.get("prazo"), "Confira o prazo.")
    return campos


def anotar(acompanhamento, campos, usuario):
    if campos:
        gravar_alteracoes(acompanhamento, campos, usuario)


def arquivos_enviados(request, ja_tem=0):
    arquivos = request.FILES.getlist("anexos")
    if ja_tem + len(arquivos) > MAXIMO_DE_ANEXOS:
        raise Erro(f"Envie no máximo {MAXIMO_DE_ANEXOS} anexos por registro.")
    for arquivo in arquivos:
        if Path(arquivo.name).suffix.lower() not in ANEXOS_ACEITOS:
            raise Erro(f"\"{arquivo.name}\": anexe PDF, imagem, Word ou Excel.")
        if arquivo.size > TAMANHO_MAXIMO:
            raise Erro(f"\"{arquivo.name}\" tem mais de 10 MB.")
    return arquivos


def guardar_anexos(registro, arquivos):
    for arquivo in arquivos:
        AnexoQuestionario.objects.create(registro=registro, nome=arquivo.name[-200:], arquivo=arquivo)


class NovoRegistroView(Base):
    tela = "gestao_questionarios"

    def post(self, request, empresa, codigo):
        get_object_or_404(Questionario, empresa_codigo=empresa, codigo=codigo)
        campos = campos_do_registro(request.data)
        proxima = proxima_acao_pedida(request.data)
        arquivos = arquivos_enviados(request)
        with transaction.atomic():
            acompanhamento, _ = AcompanhamentoQuestionario.objects.get_or_create(empresa_codigo=empresa, codigo=codigo)
            registro = RegistroQuestionario.objects.create(
                acompanhamento=acompanhamento, autor=nome_de(request.user), criado_por=request.user, **campos)
            guardar_anexos(registro, arquivos)
            anotar(acompanhamento, proxima, request.user)
        return Response({**registro_da_tela(registro), "alteracoes": alteracoes_de(acompanhamento)}, status=status.HTTP_201_CREATED)


class RegistroView(Base):
    """Corrigir (fica marcado como editado) e apagar (fica guardado como cancelado)."""
    tela = "gestao_questionarios"

    def registro(self, registro_id):
        return get_object_or_404(RegistroQuestionario, pk=registro_id, cancelado_em__isnull=True)

    def put(self, request, registro_id):
        registro = self.registro(registro_id)
        campos = campos_do_registro(request.data)
        proxima = proxima_acao_pedida(request.data)
        remover = [i for i in request.POST.getlist("remover") if i.isdigit()]
        saem = list(registro.anexos.filter(pk__in=remover))
        arquivos = arquivos_enviados(request, ja_tem=registro.anexos.count() - len(saem))
        with transaction.atomic():
            for nome, valor in campos.items():
                setattr(registro, nome, valor)
            registro.editado_em = timezone.now()
            registro.save()
            for anexo in saem:
                anexo.delete()
            guardar_anexos(registro, arquivos)
            anotar(registro.acompanhamento, proxima, request.user)
        for anexo in saem:
            anexo.arquivo.delete(save=False)  # o arquivo tirado na correção sai do servidor
        return Response({**registro_da_tela(registro), "alteracoes": alteracoes_de(registro.acompanhamento)})

    def delete(self, request, registro_id):
        registro = self.registro(registro_id)
        registro.cancelado_em, registro.cancelado_por = timezone.now(), request.user
        registro.save(update_fields=["cancelado_em", "cancelado_por"])
        return Response(status=status.HTTP_204_NO_CONTENT)


class BaixarAnexoView(Base):
    tela = "gestao_questionarios"

    def get(self, request, anexo_id):
        anexo = AnexoQuestionario.objects.filter(pk=anexo_id, registro__cancelado_em__isnull=True).first()
        if not anexo or not anexo.arquivo.storage.exists(anexo.arquivo.name):
            raise Http404
        # Sempre como download: o navegador não abre o conteúdo dentro do site
        return FileResponse(anexo.arquivo.open("rb"), as_attachment=True, filename=anexo.nome,
                            content_type="application/octet-stream")
