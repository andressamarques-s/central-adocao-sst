"""
API das telas Registrar treinamento, Consultar treinamentos e Ficha da unidade. Só a equipe, e só quem tiver a tela
liberada no acesso. Nada é apagado: cancelar um registro guarda quem cancelou e quando.
"""
from datetime import date, time
from pathlib import Path

from django.contrib.auth.models import User
from django.db import transaction
from django.db.models import Q
from django.http import FileResponse, Http404
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import BasePermission, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from . import asana_agenda
from .acesso import AREAS_ATUACAO, TelaPermitida, area_do_usuario, telas_do_usuario
from .adocao import hoje, tipo_da_empresa
from .carteira import carteira_ativa, na_carteira
from .achados import AUTOMATICOS, achados_da_unidade
from .frentes import FRENTES, POR_CHAVE, passo_manual
from .homologacao import (METODOS, NIVEIS, PIPELINE, da_unidade, exigencia, ficha, nivel_e_pipeline, nomes_das_unidades)
from .models import (AnexoAcompanhamento, ComprovanteTreinamento, DispensaTreinamento, Empresa, PassoFrente,
                     PrevisaoTreinamento, RegistroAcompanhamento, RegistroTreinamento, Treinamento, Unidade)
from .unidades import nome_busca
from .views import eh_equipe, empresas_do_usuario, empresas_para_selecao, unidades_restritas

TELAS_HOMOLOGACAO = {"registro_treinamento", "consulta_treinamentos", "ficha_unidade"}
EXTENSOES = {".pdf", ".png", ".jpg", ".jpeg", ".doc", ".docx", ".xls", ".xlsx"}
TAMANHO_MAXIMO = 10 * 1024 * 1024
MAXIMO_DE_ANEXOS = 5


class SoEquipe(BasePermission):
    message = "Só a equipe pode fazer isso"

    def has_permission(self, request, view):
        return eh_equipe(request.user)


class AlgumaTelaDeHomologacao(BasePermission):
    def has_permission(self, request, view):
        return bool(TELAS_HOMOLOGACAO & set(telas_do_usuario(request.user)))


class Erro(Exception):
    pass


class Base(APIView):
    permission_classes = [IsAuthenticated, SoEquipe, TelaPermitida]

    def handle_exception(self, excecao):
        if isinstance(excecao, Erro):
            return Response({"erro": str(excecao)}, status=status.HTTP_400_BAD_REQUEST)
        return super().handle_exception(excecao)


def nome_de(usuario):
    return usuario.get_full_name() or usuario.username


def texto(dados, campo, limite, obrigatorio=""):
    valor = " ".join(str(dados.get(campo) or "").split()) if limite <= 255 else str(dados.get(campo) or "").strip()
    if obrigatorio and not valor:
        raise Erro(obrigatorio)
    if len(valor) > limite:
        raise Erro(f"Texto longo demais (máximo de {limite} caracteres).")
    return valor


def hora(horario):
    return horario.strftime("%H:%M") if horario else ""


def ler_horario(dados):
    """Horário "HH:MM", sempre opcional."""
    horario = str(dados.get("horario") or "")
    if not horario:
        return None
    try:
        return time.fromisoformat(horario).replace(second=0, microsecond=0)
    except ValueError:
        raise Erro("Confira o horário.")


def nomes_sem_repetir(lista):
    """Nomes de participantes sem espaços sobrando; o mesmo nome entra uma vez."""
    nomes, vistos = [], set()
    for nome in lista if isinstance(lista, list) else []:
        nome = " ".join(str(nome).split())[:150]
        if nome and nome_busca(nome) not in vistos:
            vistos.add(nome_busca(nome))
            nomes.append(nome)
    return nomes


def unidade_pedida(dados):
    empresa = Empresa.objects.filter(ativo=True, codigo=str(dados.get("empresa") or "")).first()
    unidade = empresa and Unidade.objects.filter(empresa_codigo=empresa.codigo, codigo=str(dados.get("unidade") or "")).first()
    if not unidade:
        raise Erro("Escolha a empresa e a unidade.")
    return empresa, unidade


def comprovantes_de(registros):
    """{id do registro: [{id, nome}]} só com os comprovantes que não foram retirados."""
    por_registro = {}
    ligacoes = ComprovanteTreinamento.registros.through.objects.filter(
        registrotreinamento_id__in=[r.id for r in registros], comprovantetreinamento__cancelado_em__isnull=True
    ).order_by("comprovantetreinamento_id").values_list(
        "registrotreinamento_id", "comprovantetreinamento_id", "comprovantetreinamento__nome")
    for registro, comprovante, nome in ligacoes:
        por_registro.setdefault(registro, []).append({"id": comprovante, "nome": nome})
    return por_registro


def serializar_treinamento(r, nomes, comprovantes):
    empresa, unidade = nomes[(r.empresa_codigo, r.unidade_codigo)]
    return {"id": r.id, "empresa_codigo": r.empresa_codigo, "unidade_codigo": r.unidade_codigo, "empresa": empresa,
            "unidade": unidade, "treinamento": r.treinamento.nome, "data": r.data, "horario": hora(r.horario), "instrutor": r.instrutor,
            "participantes": r.participantes, "tipo": r.tipo, "da_planilha": r.da_planilha,
            "registrado_por": nome_de(r.criado_por) if r.criado_por else "", "comprovantes": comprovantes.get(r.id, [])}


def da_carteira(usuario, registros):
    """Com "Minha carteira" ligada, só os registros dos locais dela."""
    if carteira_ativa(usuario) is None:
        return registros
    return [r for r in registros if na_carteira(usuario, r.empresa_codigo, r.unidade_codigo)]


def serializar_varios(registros):
    nomes = nomes_das_unidades({(r.empresa_codigo, r.unidade_codigo) for r in registros})
    comprovantes = comprovantes_de(registros)
    return [serializar_treinamento(r, nomes, comprovantes) for r in registros]


class OpcoesView(APIView):
    """O que os formulários das três telas precisam."""
    permission_classes = [IsAuthenticated, SoEquipe, AlgumaTelaDeHomologacao]

    def get(self, request):
        equipe = User.objects.filter(is_active=True).filter(Q(is_superuser=True) | Q(perfil_acesso__todas_empresas=True))
        tipos = {e["codigo"]: tipo_da_empresa(e) for e in Empresa.objects.values("codigo", "nome", "tipo")}
        return Response({
            "empresas": [{"codigo": e["codigo"], "nome": e["nome"], "tipo": tipos.get(e["codigo"], "sede")}
                         for e in empresas_para_selecao(request.user)],
            "treinamentos": [{"id": t.id, "nome": t.nome, "hospital": exigencia(t, "hospital"), "sede": exigencia(t, "sede")}
                             for t in Treinamento.objects.filter(ativo=True)],
            "instrutores": sorted({nome_de(u) for u in equipe}, key=nome_busca),
            "areas": [{"chave": c, "nome": n} for c, n in AREAS_ATUACAO],
            "area": area_do_usuario(request.user), "nome": nome_de(request.user),
            "niveis": NIVEIS, "pipeline": PIPELINE, "metodos": METODOS, "hoje": hoje(),
            "frentes": [{"chave": f["chave"], "nome": f["nome"]} for f in FRENTES],
        })


class UnidadesView(APIView):
    permission_classes = [IsAuthenticated, SoEquipe, AlgumaTelaDeHomologacao]

    def get(self, request):
        empresa = request.query_params.get("empresa") or ""
        unidades = Unidade.objects.filter(empresa_codigo=empresa, ativa=True)
        return Response([{"codigo": u.codigo, "nome": u.nome} for u in unidades.order_by("nome")
                         if na_carteira(request.user, empresa, u.codigo)])


class RegistrarTreinamentoView(Base):
    tela = "registro_treinamento"

    def get(self, request):
        """Os últimos registrados e, com unidade e treinamento escolhidos, quem já fez aquele treinamento ali."""
        ativos = RegistroTreinamento.objects.filter(cancelado_em__isnull=True)
        recentes = ativos.filter(da_planilha=False).select_related("treinamento", "criado_por").order_by("-criado_em")
        if carteira_ativa(request.user) is not None:
            recentes = da_carteira(request.user, list(recentes.filter(empresa_codigo__in=list(carteira_ativa(request.user)))))
        ultimos = list(recentes[:4])
        dados = {"ultimos": serializar_varios(ultimos), "ja_treinados": [], "sem_nomes": False}
        pedido = request.query_params
        codigos = [c for c in str(pedido.get("unidades") or "").split(",") if c]
        if pedido.get("empresa") and codigos and str(pedido.get("treinamento") or "").isdigit():
            dados["por_unidade"] = {}
            for codigo in codigos:
                anteriores = da_unidade(RegistroTreinamento, pedido["empresa"], codigo).filter(
                    treinamento_id=pedido["treinamento"])
                dados["por_unidade"][codigo] = {"ja_treinados": sorted({nome_busca(p) for r in anteriores for p in r.participantes}),
                                                "sem_nomes": any(not r.participantes for r in anteriores)}
        return Response(dados)

    def post(self, request):
        """
        Um treinamento pode valer para várias unidades: cada uma com seus participantes e seu próprio registro.
        Uma chamada com vários treinamentos (vinda da agenda) informa `treinamentos` em cada unidade: os mesmos
        participantes valem para todos, num registro por unidade e treinamento.
        """
        pedidas = request.data.get("unidades")
        if not isinstance(pedidas, list):  # uma unidade só
            pedidas = [{"unidade": request.data.get("unidade"), "participantes": request.data.get("participantes")}]
        cadastro = {str(t.id): t for t in Treinamento.objects.filter(ativo=True)}
        escolhidas = {}
        for item in pedidas:
            item = item if isinstance(item, dict) else {}
            empresa, unidade = unidade_pedida({"empresa": request.data.get("empresa"), "unidade": item.get("unidade")})
            if unidade.codigo in escolhidas:
                raise Erro(f"A unidade {unidade.nome} está repetida.")
            pedidos = item.get("treinamentos")
            if not isinstance(pedidos, list):
                pedidos = [request.data.get("treinamento")]
            ids = list(dict.fromkeys(str(i or "") for i in pedidos))
            if not ids or any(i not in cadastro for i in ids):
                raise Erro("Escolha o treinamento.")
            escolhidas[unidade.codigo] = (unidade, nomes_sem_repetir(item.get("participantes")), [cadastro[i] for i in ids])
        if not escolhidas:
            raise Erro("Escolha a empresa e a unidade.")
        try:
            data = date.fromisoformat(str(request.data.get("data") or ""))
        except ValueError:
            raise Erro("Informe a data.")
        if data > hoje():
            raise Erro("A data não pode ser futura.")
        for unidade, participantes, _ in escolhidas.values():
            if not participantes:
                raise Erro(f"Adicione pelo menos um participante em {unidade.nome}.")
        tipo = request.data.get("tipo")
        instrutor = texto(request.data, "instrutor", 150, "Escolha quem realizou.")
        horario = ler_horario(request.data)
        # Sem horário informado: vale o que estava marcado na previsão daquele dia
        marcados = {(u, t): h for u, t, h in PrevisaoTreinamento.objects.filter(
            cancelado_em__isnull=True, empresa_codigo=empresa.codigo, unidade_codigo__in=list(escolhidas), data=data)
            .values_list("unidade_codigo", "treinamento_id", "horario")}
        with transaction.atomic():  # ou salva tudo, ou nada
            criados, desfeitas = [], 0
            for unidade, participantes, treinamentos in escolhidas.values():
                criados += [RegistroTreinamento.objects.create(
                    empresa_codigo=empresa.codigo, unidade_codigo=unidade.codigo, treinamento=treinamento, data=data,
                    horario=horario or marcados.get((unidade.codigo, treinamento.id)), instrutor=instrutor,
                    participantes=participantes,
                    tipo=tipo if tipo == RegistroTreinamento.REVISAO else RegistroTreinamento.NOVO, criado_por=request.user).id
                    for treinamento in treinamentos]
                # Feito é feito: o "não se aplica" desse treinamento na unidade deixa de valer, mas fica guardado
                desfeitas += DispensaTreinamento.objects.filter(
                    empresa_codigo=empresa.codigo, unidade_codigo=unidade.codigo, treinamento__in=treinamentos,
                    cancelado_em__isnull=True).update(cancelado_em=timezone.now(), cancelado_por=request.user)
        asana_agenda.reenviar_dos_locais(empresa.codigo, [(u.codigo, t.id) for u, _, lista in escolhidas.values() for t in lista])
        return Response({"id": criados[0], "ids": criados, "desfez_nao_se_aplica": bool(desfeitas)},
                        status=status.HTTP_201_CREATED)


def realizados_visiveis(usuario, empresa="", unidade=""):
    """Treinamentos realizados que a pessoa vê. Sem empresa escolhida, como nas telas gerais, sem as de teste/base."""
    qs = RegistroTreinamento.objects.filter(cancelado_em__isnull=True).select_related("treinamento", "criado_por")
    if empresa:
        qs = qs.filter(empresa_codigo=empresa)
        return qs.filter(unidade_codigo=unidade) if unidade else qs
    gerais = list(empresas_do_usuario(usuario).values_list("codigo", flat=True))
    return qs.filter(empresa_codigo__in=gerais + list(unidades_restritas(usuario)))


class ConsultarTreinamentosView(Base):
    tela = "consulta_treinamentos"

    def get(self, request):
        pedido = request.query_params
        qs = realizados_visiveis(request.user, pedido.get("empresa"), pedido.get("unidade"))
        try:
            if pedido.get("de"):
                qs = qs.filter(data__gte=date.fromisoformat(pedido["de"]))
            if pedido.get("ate"):
                qs = qs.filter(data__lte=date.fromisoformat(pedido["ate"]))
        except ValueError:
            raise Erro("Datas no formato AAAA-MM-DD")
        if str(pedido.get("treinamento") or "").isdigit():
            qs = qs.filter(treinamento_id=pedido["treinamento"])
        if pedido.get("tipo"):
            qs = qs.filter(tipo=pedido["tipo"])
        return Response(serializar_varios(da_carteira(request.user, list(qs.order_by("-data", "-id")))))


class Cancelar(Base):
    modelo = None
    so_do_ano = False  # na ficha, o que é de ano anterior é só consulta

    def delete(self, request, registro_id):
        registro = self.modelo.objects.filter(pk=registro_id, cancelado_em__isnull=True).first()
        if not registro:
            raise Http404
        if self.so_do_ano and registro.data.year != hoje().year:
            raise Erro("A ficha de ano anterior é só para consulta.")
        registro.cancelado_em, registro.cancelado_por = timezone.now(), request.user
        registro.save(update_fields=["cancelado_em", "cancelado_por"])
        self.depois(registro)
        return Response(status=status.HTTP_204_NO_CONTENT)

    def depois(self, registro):
        """O que cada tela faz além de cancelar."""


class CancelarTreinamentoView(Cancelar):
    tela, modelo = "consulta_treinamentos", RegistroTreinamento

    def depois(self, registro):
        asana_agenda.reenviar_dos_locais(registro.empresa_codigo, [(registro.unidade_codigo, registro.treinamento_id)])


class CancelarPassoView(Cancelar):
    """Desmarcar um passo da frente (fica guardado quem desmarcou)."""
    tela, modelo, so_do_ano = "ficha_unidade", PassoFrente, True


class CancelarRegistroView(Cancelar):
    tela, modelo, so_do_ano = "ficha_unidade", RegistroAcompanhamento, True


class FichaView(Base):
    tela = "ficha_unidade"

    def get(self, request):
        ano = str(request.query_params.get("ano") or "")
        if ano and not (ano.isdigit() and 2000 <= int(ano) <= hoje().year):
            raise Erro("Ano inválido.")
        return Response(ficha(*unidade_pedida(request.query_params), int(ano) if ano else None))


class PassosView(Base):
    """
    Marca um passo de uma frente como feito, hoje, por quem está usando. O de treinamento vem do Registrar treinamento.
    Num passo automático, marcar é confirmar o que o sistema encontrou: a origem e o achado são guardados (lidos aqui
    de novo, não do que a tela mandou). Sem nada encontrado, fica marcado à mão.
    """
    tela = "ficha_unidade"

    def post(self, request):
        empresa, unidade = unidade_pedida(request.data)
        frente, passo = str(request.data.get("frente") or ""), str(request.data.get("passo") or "")
        if not passo_manual(frente, passo):
            raise Erro("Passo desconhecido.")
        if da_unidade(PassoFrente, empresa.codigo, unidade.codigo).filter(frente=frente, passo=passo, data__year=hoje().year).exists():
            raise Erro("Este passo já está marcado.")
        achado = achados_da_unidade(empresa.codigo, unidade.codigo).get((frente, passo)) if (frente, passo) in AUTOMATICOS else None
        marcado = PassoFrente.objects.create(
            empresa_codigo=empresa.codigo, unidade_codigo=unidade.codigo, frente=frente, passo=passo,
            origem=achado["origem"] if achado else "", achado=achado["texto"] if achado else "",
            area=area_do_usuario(request.user), autor=nome_de(request.user), data=hoje(), criado_por=request.user)
        return Response({"id": marcado.id}, status=status.HTTP_201_CREATED)


class RegistrosView(Base):
    """Nota, atividade, mudança de nível ou de etapa do pipeline. A nota é obrigatória em todas. Aceita anexos."""
    tela = "ficha_unidade"

    def post(self, request):
        empresa, unidade = unidade_pedida(request.data)
        nota = texto(request.data, "nota", 2000, "Escreva a nota antes de continuar.")
        acao = request.data.get("acao") or "nota"
        atuais = nivel_e_pipeline(da_unidade(RegistroAcompanhamento, empresa.codigo, unidade.codigo).filter(data__year=hoje().year))
        frente = str(request.data.get("frente") or "")
        if frente and frente not in POR_CHAVE:
            raise Erro("Frente desconhecida.")
        campos = {"tipo": RegistroAcompanhamento.NOTA, "texto": nota, "frente": frente}
        if acao == "nota":
            metodo = str(request.data.get("metodo") or "")
            if metodo:
                if metodo not in METODOS:
                    raise Erro("Método desconhecido.")
                campos.update(tipo=RegistroAcompanhamento.ATIVIDADE, metodo=metodo)
        elif acao == "nivel":
            valor = str(request.data.get("valor") or "")
            if not valor.isdigit() or not 1 <= int(valor) <= len(NIVEIS):
                raise Erro("Escolha o nível.")
            campos.update(tipo=RegistroAcompanhamento.NIVEL, valor=int(valor),
                          texto=f"Nível alterado para {valor} – {NIVEIS[int(valor) - 1]}. {nota}")
        elif acao in ("avancar", "voltar"):
            destino = atuais[1] + (1 if acao == "avancar" else -1)
            if not 0 <= destino < len(PIPELINE):
                raise Erro("Não há etapa nessa direção.")
            verbo = "Avançou" if acao == "avancar" else "Voltou"
            campos.update(tipo=RegistroAcompanhamento.PIPELINE, valor=destino, texto=f"{verbo} para {PIPELINE[destino]}. {nota}")
        else:
            raise Erro("Ação desconhecida.")

        arquivos = request.FILES.getlist("anexos")
        if len(arquivos) > MAXIMO_DE_ANEXOS:
            raise Erro(f"Envie no máximo {MAXIMO_DE_ANEXOS} anexos por registro.")
        for arquivo in arquivos:
            if Path(arquivo.name).suffix.lower() not in EXTENSOES:
                raise Erro(f"\"{arquivo.name}\": anexe PDF, imagem, Word ou Excel.")
            if arquivo.size > TAMANHO_MAXIMO:
                raise Erro(f"\"{arquivo.name}\" tem mais de 10 MB.")

        with transaction.atomic():
            registro = RegistroAcompanhamento.objects.create(
                empresa_codigo=empresa.codigo, unidade_codigo=unidade.codigo, area=area_do_usuario(request.user),
                autor=nome_de(request.user), data=hoje(), criado_por=request.user, **campos)
            for arquivo in arquivos:
                AnexoAcompanhamento.objects.create(registro=registro, nome=arquivo.name[-200:], arquivo=arquivo)
        return Response({"id": registro.id}, status=status.HTTP_201_CREATED)


class AnexoView(Base):
    tela = "ficha_unidade"

    def get(self, request, anexo_id):
        anexo = AnexoAcompanhamento.objects.filter(pk=anexo_id, registro__cancelado_em__isnull=True).first()
        if not anexo or not anexo.arquivo.storage.exists(anexo.arquivo.name):
            raise Http404
        # Sempre como download: o navegador não abre o conteúdo dentro do site
        return FileResponse(anexo.arquivo.open("rb"), as_attachment=True, filename=anexo.nome,
                            content_type="application/octet-stream")
