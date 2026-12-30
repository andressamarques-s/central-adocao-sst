"""
Contatos das unidades: regras de negócio (passo 3). A API e a importação em massa usam estas funções; as views só
orquestram. Regras herdadas do Apps Script: inativar em vez de excluir, detectar duplicidade, registrar o log campo a
campo e (novo) controle de concorrência por `versao` e aviso na troca de e-mail.

Todas as funções que gravam recebem `usuario` (User ou None) e rodam em transaction.atomic().
"""
import json
from collections import defaultdict

from django.db import transaction
from django.db.models import CharField
from django.db.models.functions import Coalesce
from django.db.models import Count, OuterRef, Q, Subquery

from . import contatos as c
from .models import ContatoUnidade, Empresa, Funcao, LogContato, Pessoa, Uniao, Unidade, Vinculo
from .unidades import nome_busca

MAX_CAMPO = 200


# --- erros que a API traduz em resposta HTTP -----------------------------------------------------------------------

class ErroContato(Exception):
    status = 400

    def __init__(self, mensagem, **extra):
        super().__init__(mensagem)
        self.mensagem, self.extra = mensagem, extra


class NaoEncontrado(ErroContato):
    status = 404


class ConflitoVersao(ErroContato):
    """Alguém salvou antes: a versão enviada não é mais a do banco."""
    status = 409


class ConfirmacaoNecessaria(ErroContato):
    """Ação que só vale com o "estou ciente" do usuário (ex.: troca de e-mail). `avisos` explica o impacto."""
    status = 409


class SimilaresEncontrados(ErroContato):
    status = 409


# --- validação e padronização ---------------------------------------------------------------------------------------

def validar_pessoa(dados, parcial=False):
    """Valida no servidor (o navegador pode ser burlado) e padroniza. `parcial`: só os campos presentes (PATCH)."""
    limpo, erros = {}, []
    if not parcial or "nome" in dados:
        nome = c.texto(dados.get("nome"))
        if not nome:
            erros.append("Nome é obrigatório")
        elif len(nome) > MAX_CAMPO:
            erros.append(f"Nome excede {MAX_CAMPO} caracteres")
        limpo["nome"] = nome
    if not parcial or "email" in dados:
        bruto = c.texto(dados.get("email"))
        if not c.email_valido(bruto):  # valida o texto digitado: normalizar tiraria um espaço no meio e "validaria"
            erros.append("E-mail inválido")
        limpo["email"] = c.email_normalizado(bruto)
    if not parcial or "telefone" in dados:
        telefone = c.texto(dados.get("telefone"))
        if telefone and not c.telefone_valido(telefone):
            erros.append("Telefone inválido (informe DDD + número)")
        limpo["telefone"] = telefone
    if not parcial or "tipo" in dados:
        tipo = c.texto(dados.get("tipo")).upper().replace("É", "E") or Pessoa.PESSOAL
        if tipo not in (Pessoa.PESSOAL, Pessoa.GENERICO):
            erros.append("Tipo deve ser Pessoal ou Genérico")
        limpo["tipo"] = tipo
    if erros:
        raise ErroContato("; ".join(erros), erros=erros)
    return limpo


def obter_funcao(nome):
    """Reaproveita a grafia existente (sem acento/maiúsculas) para não criar variações. Devolve (Funcao, criada)."""
    nome = c.texto(nome)
    if not nome:
        raise ErroContato("Função é obrigatória")
    if len(nome) > MAX_CAMPO:
        raise ErroContato(f"Função excede {MAX_CAMPO} caracteres")
    return Funcao.objects.get_or_create(nome_busca=c.normalizar(nome), defaults={"nome": nome})


# --- log -----------------------------------------------------------------------------------------------------------

def registrar(usuario, acao, objeto, objeto_id, campo="", antes="", depois=""):
    LogContato.objects.create(usuario=usuario, acao=acao, objeto=objeto, objeto_id=objeto_id, campo=campo,
                              valor_anterior=str(antes or ""), valor_novo=str(depois or ""))


def _registrar_diferencas(usuario, objeto, instancia, antes, depois, acao="ATUALIZAÇÃO"):
    for campo, valor in depois.items():
        if str(antes.get(campo) or "") != str(valor or ""):
            registrar(usuario, acao, objeto, instancia.id, campo, antes.get(campo), valor)


# --- ligação com as telas de envio de e-mail -------------------------------------------------------------------------

def sincronizar_envio(vinculo, usuario=None):
    """
    O e-mail do vínculo ativo vira destinatário da unidade nas telas de envio (ContatoUnidade). Inativo: sai de lá.
    """
    unidade, pessoa = vinculo.unidade, vinculo.pessoa
    chave = {"empresa_codigo": unidade.empresa_codigo, "unidade_codigo": unidade.codigo, "email": pessoa.email}
    if vinculo.status == Vinculo.ATIVO and pessoa.ativa:
        ContatoUnidade.objects.get_or_create(**chave, defaults={"criado_por": usuario})
    else:
        ContatoUnidade.objects.filter(**chave).delete()


def avisos_troca_email(pessoa, novo_email):
    """Texto do que muda quando o e-mail da pessoa é trocado (mostrado ao usuário antes de confirmar)."""
    avisos = [f"Você vai trocar o e-mail de {pessoa.nome}: de {pessoa.email} para {novo_email}."]
    ativos = list(pessoa.vinculos.filter(status=Vinculo.ATIVO).select_related("unidade"))
    if ativos:
        nomes = ", ".join(v.unidade.nome for v in ativos[:5]) + ("…" if len(ativos) > 5 else "")
        avisos.append(f"Este e-mail está vinculado a {len(ativos)} unidade(s): {nomes}.")
    em_envio = ContatoUnidade.objects.filter(email=pessoa.email).count()
    if em_envio:
        avisos.append(f"Ele é destinatário nas telas de envio de e-mail de {em_envio} unidade(s). "
                      "Ao confirmar, o novo e-mail passa a receber no lugar do antigo.")
    return avisos


# --- duplicidade ---------------------------------------------------------------------------------------------------

def localizar_similares(nome, telefone, excluir_email="", limite=5):
    """Pessoas já cadastradas com o mesmo nome ou o mesmo telefone (e e-mail diferente). Só vale para PESSOAL."""
    alvo, digitos = c.normalizar(nome), c.so_digitos(telefone)
    achadas = []
    for p in Pessoa.objects.filter(tipo=Pessoa.PESSOAL).exclude(email=excluir_email):
        pontos = (3 if alvo and p.nome_busca == alvo else 0) + (2 if len(digitos) >= 8 and c.so_digitos(p.telefone) == digitos else 0)
        if pontos >= 2:
            achadas.append((pontos, p))
    achadas.sort(key=lambda x: -x[0])
    return [{"id": p.id, "nome": p.nome, "email": p.email, "telefone": p.telefone, "pontos": pts} for pts, p in achadas[:limite]]


# --- operações -----------------------------------------------------------------------------------------------------

def incluir_contato(dados, usuario, ignorar_similares=False):
    """
    Inclui a pessoa (se o e-mail ainda não existe) e o vínculo com a unidade/função. Se existirem pessoas parecidas e
    `ignorar_similares` não vier, não grava e levanta SimilaresEncontrados para o usuário decidir.
    """
    limpo = validar_pessoa(dados)
    unidade = Unidade.objects.filter(pk=dados.get("unidade_id")).first()
    if not unidade:
        raise ErroContato("Escolha a unidade")
    nome_funcao = c.texto(dados.get("funcao"))
    pessoa = Pessoa.objects.filter(email=limpo["email"]).first()
    if pessoa is None and limpo["tipo"] == Pessoa.PESSOAL and not ignorar_similares:
        similares = localizar_similares(limpo["nome"], limpo["telefone"])
        if similares:
            raise SimilaresEncontrados("Já existem contatos parecidos", similares=similares)

    with transaction.atomic():
        funcao, _ = obter_funcao(nome_funcao)
        pessoa_nova = pessoa is None
        if pessoa_nova:
            pessoa = Pessoa.objects.create(**limpo, nome_busca=c.normalizar(limpo["nome"]), atualizado_por=usuario)
            registrar(usuario, "INCLUSÃO", "pessoa", pessoa.id, "registro completo", "",
                      json.dumps({k: limpo[k] for k in ("nome", "email", "telefone", "tipo")}, ensure_ascii=False))
        elif not pessoa.ativa:
            pessoa.ativa = True
            pessoa.save(update_fields=["ativa", "atualizado_em"])
        vinculo = Vinculo.objects.filter(pessoa=pessoa, unidade=unidade, funcao=funcao).first()
        if vinculo and vinculo.status == Vinculo.ATIVO:
            raise ErroContato("Este contato já está cadastrado nesta unidade com esta função")
        if vinculo:  # estava inativo: reativa em vez de duplicar
            vinculo.status, vinculo.versao, vinculo.atualizado_por = Vinculo.ATIVO, vinculo.versao + 1, usuario
            vinculo.save()
            registrar(usuario, "REATIVAÇÃO", "vinculo", vinculo.id, "status", Vinculo.INATIVO, Vinculo.ATIVO)
        else:
            vinculo = Vinculo.objects.create(pessoa=pessoa, unidade=unidade, funcao=funcao, atualizado_por=usuario)
            registrar(usuario, "INCLUSÃO", "vinculo", vinculo.id, "registro completo", "",
                      json.dumps({"unidade": unidade.nome, "funcao": funcao.nome}, ensure_ascii=False))
        sincronizar_envio(vinculo, usuario)
    return {"pessoa": pessoa, "vinculo": vinculo, "pessoa_nova": pessoa_nova}


def _conferir_versao(instancia, versao, o_que):
    if versao is None:
        raise ErroContato("Informe a versão do registro (campo versao)")
    if int(versao) != instancia.versao:
        raise ConflitoVersao(f"Este {o_que} foi alterado por outra pessoa. Recarregue e tente de novo.",
                             versao_atual=instancia.versao)


def atualizar_pessoa(pessoa_id, dados, usuario, confirmar_troca_email=False):
    """
    Atualiza nome, telefone, tipo e e-mail da pessoa (vale para todos os locais de uma vez). `dados["versao"]` é a versão
    lida pela tela: se não bater, ConflitoVersao (409). Trocar o e-mail exige `confirmar_troca_email` (antes, devolve
    ConfirmacaoNecessaria com os avisos).
    """
    campos = {k: v for k, v in dados.items() if k in ("nome", "email", "telefone", "tipo")}
    limpo = validar_pessoa(campos, parcial=True)
    with transaction.atomic():
        pessoa = Pessoa.objects.filter(pk=pessoa_id).first()
        if not pessoa:
            raise NaoEncontrado("Contato não encontrado")
        _conferir_versao(pessoa, dados.get("versao"), "contato")
        troca_email = "email" in limpo and limpo["email"] != pessoa.email
        if troca_email:
            outro = Pessoa.objects.filter(email=limpo["email"]).exclude(pk=pessoa.pk).first()
            if outro:
                raise ErroContato(f"O e-mail {limpo['email']} já pertence a {outro.nome}")
            if not confirmar_troca_email:
                raise ConfirmacaoNecessaria("Confirme a troca de e-mail", avisos=avisos_troca_email(pessoa, limpo["email"]))
        antes = {k: getattr(pessoa, k) for k in limpo}
        if all(str(antes[k] or "") == str(limpo[k] or "") for k in limpo):
            return {"pessoa": pessoa, "alterado": False}

        vinculos = list(pessoa.vinculos.select_related("unidade"))
        if troca_email:  # tira o e-mail antigo das telas de envio; o novo entra abaixo
            for v in vinculos:
                ContatoUnidade.objects.filter(empresa_codigo=v.unidade.empresa_codigo, unidade_codigo=v.unidade.codigo,
                                              email=pessoa.email).delete()
        for campo, valor in limpo.items():
            setattr(pessoa, campo, valor)
        if "nome" in limpo:
            pessoa.nome_busca = c.normalizar(limpo["nome"])
        pessoa.versao += 1
        pessoa.atualizado_por = usuario
        pessoa.save()
        _registrar_diferencas(usuario, "pessoa", pessoa, antes, limpo)
        if troca_email:
            for v in vinculos:
                sincronizar_envio(v, usuario)
    return {"pessoa": pessoa, "alterado": True}


def atualizar_vinculo(vinculo_id, dados, usuario):
    """Troca a função, o status e/ou a unidade (transferência) de um vínculo. Exige `versao` do vínculo."""
    with transaction.atomic():
        vinculo = Vinculo.objects.select_related("pessoa", "unidade", "funcao").filter(pk=vinculo_id).first()
        if not vinculo:
            raise NaoEncontrado("Vínculo não encontrado")
        _conferir_versao(vinculo, dados.get("versao"), "vínculo")
        antes = {"funcao": vinculo.funcao.nome, "status": vinculo.status, "unidade": vinculo.unidade.nome}
        novo = dict(antes)
        unidade_antiga = vinculo.unidade
        if dados.get("unidade_id") and int(dados["unidade_id"]) != vinculo.unidade_id:  # transferência
            nova = Unidade.objects.filter(pk=dados["unidade_id"], ativa=True).first()
            if not nova:
                raise ErroContato("Unidade de destino não encontrada")
            if Vinculo.objects.filter(pessoa=vinculo.pessoa, unidade=nova, funcao=vinculo.funcao).exclude(pk=vinculo.pk).exists():
                raise ErroContato("Esta pessoa já tem esta função na unidade de destino")
            vinculo.unidade, novo["unidade"] = nova, nova.nome
        if "funcao" in dados:
            funcao, _ = obter_funcao(dados["funcao"])
            if Vinculo.objects.filter(pessoa=vinculo.pessoa, unidade=vinculo.unidade, funcao=funcao).exclude(pk=vinculo.pk).exists():
                raise ErroContato("Esta pessoa já tem esta função nesta unidade")
            vinculo.funcao, novo["funcao"] = funcao, funcao.nome
        if "status" in dados:
            if dados["status"] not in (Vinculo.ATIVO, Vinculo.INATIVO):
                raise ErroContato("Status inválido")
            vinculo.status = novo["status"] = dados["status"]
        if novo == antes:
            return {"vinculo": vinculo, "alterado": False}
        vinculo.versao += 1
        vinculo.atualizado_por = usuario
        vinculo.save()
        acao = "ATUALIZAÇÃO"
        if novo["unidade"] != antes["unidade"]:
            acao = "TRANSFERÊNCIA"
            # o e-mail deixa de ser destinatário da unidade antiga (a não ser que ele ainda tenha outro vínculo ativo lá)
            if not Vinculo.objects.filter(pessoa=vinculo.pessoa, unidade=unidade_antiga, status=Vinculo.ATIVO).exists():
                ContatoUnidade.objects.filter(empresa_codigo=unidade_antiga.empresa_codigo, unidade_codigo=unidade_antiga.codigo,
                                              email=vinculo.pessoa.email).delete()
        elif novo["status"] != antes["status"] and novo["funcao"] == antes["funcao"]:
            acao = "INATIVAÇÃO" if novo["status"] == Vinculo.INATIVO else "REATIVAÇÃO"
        _registrar_diferencas(usuario, "vinculo", vinculo, antes, novo, acao)
        sincronizar_envio(vinculo, usuario)
    return {"vinculo": vinculo, "alterado": True}


def adicionar_vinculo(pessoa_id, dados, usuario):
    """Liga uma pessoa já cadastrada a mais uma unidade (é o caso de quem responde por vários locais)."""
    pessoa = Pessoa.objects.filter(pk=pessoa_id).first()
    if not pessoa:
        raise NaoEncontrado("Contato não encontrado")
    return incluir_contato({"nome": pessoa.nome, "email": pessoa.email, "telefone": pessoa.telefone, "tipo": pessoa.tipo,
                            "unidade_id": dados.get("unidade_id"), "funcao": dados.get("funcao")}, usuario,
                           ignorar_similares=True)


def alterar_status_pessoa(pessoa_id, ativa, usuario, versao):
    """Inativa (ou reativa) a pessoa. Inativar também inativa todos os vínculos ativos; reativar só marca a pessoa."""
    with transaction.atomic():
        pessoa = Pessoa.objects.filter(pk=pessoa_id).first()
        if not pessoa:
            raise NaoEncontrado("Contato não encontrado")
        _conferir_versao(pessoa, versao, "contato")
        if pessoa.ativa == ativa:
            return pessoa
        pessoa.ativa, pessoa.versao, pessoa.atualizado_por = ativa, pessoa.versao + 1, usuario
        pessoa.save()
        registrar(usuario, "REATIVAÇÃO" if ativa else "INATIVAÇÃO", "pessoa", pessoa.id, "ativa", not ativa, ativa)
        if not ativa:
            for v in pessoa.vinculos.filter(status=Vinculo.ATIVO).select_related("unidade", "pessoa"):
                v.status, v.versao, v.atualizado_por = Vinculo.INATIVO, v.versao + 1, usuario
                v.save()
                registrar(usuario, "INATIVAÇÃO", "vinculo", v.id, "status", Vinculo.ATIVO, Vinculo.INATIVO)
                sincronizar_envio(v, usuario)
    return pessoa


def desfazer_alteracao(log_id, usuario):
    """
    Restaura o valor anterior de uma alteração do histórico (nome, telefone, tipo, função ou status). Só vale se o campo
    ainda tem o valor que a alteração gravou; senão alguém mexeu depois e a pessoa decide à mão. E-mail não é revertido
    aqui (a troca de e-mail tem o seu próprio aviso).
    """
    log = LogContato.objects.filter(pk=log_id, acao__in=["ATUALIZAÇÃO", "INATIVAÇÃO", "REATIVAÇÃO"]).first()
    if not log or not log.campo:
        raise NaoEncontrado("Alteração não encontrada")
    if log.objeto == "pessoa" and log.campo in ("nome", "telefone", "tipo"):
        pessoa = Pessoa.objects.filter(pk=log.objeto_id).first()
        if not pessoa or str(getattr(pessoa, log.campo) or "") != log.valor_novo:
            raise ConflitoVersao("O valor já foi alterado depois desta mudança; não dá para desfazer automaticamente.")
        return atualizar_pessoa(pessoa.id, {log.campo: log.valor_anterior, "versao": pessoa.versao}, usuario)
    if log.objeto == "vinculo" and log.campo in ("funcao", "status"):
        vinculo = Vinculo.objects.select_related("funcao").filter(pk=log.objeto_id).first()
        atual = vinculo and (vinculo.funcao.nome if log.campo == "funcao" else vinculo.status)
        if not vinculo or atual != log.valor_novo:
            raise ConflitoVersao("O valor já foi alterado depois desta mudança; não dá para desfazer automaticamente.")
        return atualizar_vinculo(vinculo.id, {log.campo: log.valor_anterior, "versao": vinculo.versao}, usuario)
    raise ErroContato("Este tipo de alteração não pode ser desfeito automaticamente")


# --- importação em massa: a mesma regra para a prévia e para a gravação --------------------------------------------------

SEM_UNIAO = "(Sem união)"


def _tipo_da_planilha(valor):
    """'Setor (e-mail compartilhado)' ou 'Genérico' -> GENERICO; 'Pessoa'/'Pessoal'/vazio -> PESSOAL."""
    t = c.normalizar(valor)
    if t.startswith(("setor", "gener")):
        return Pessoa.GENERICO
    if t in ("", "pessoa", "pessoal"):
        return Pessoa.PESSOAL
    raise ErroContato("Tipo de e-mail inválido (escolha Pessoa ou Setor na lista)")


def _unidade_da_planilha(dados):
    """Acha a unidade pelo NOME da associação e da unidade (a planilha não tem códigos do SOC)."""
    associacao, nome = c.normalizar(dados.get("associacao")), c.normalizar(dados.get("unidade_nome"))
    uniao = c.normalizar(dados.get("uniao"))
    empresas = {e.codigo: e for e in Empresa.objects.select_related("uniao") if c.normalizar(e.nome) == associacao}
    if not empresas:
        raise ErroContato("Associação não encontrada (escolha na lista da planilha)")
    achadas = [u for u in Unidade.objects.filter(empresa_codigo__in=empresas).select_related("uniao") if c.normalizar(u.nome) == nome]
    if uniao:  # com a união informada, só vale a unidade daquela união (a mesma associação pode ter unidades de uniões diferentes)
        alvo = "" if uniao == c.normalizar(SEM_UNIAO) else uniao
        achadas = [u for u in achadas if c.normalizar(_uniao_da_unidade(u, empresas[u.empresa_codigo])) == alvo]
    if not achadas:
        raise ErroContato("Unidade não encontrada nesta união e associação (escolha nas listas da planilha)")
    if len(achadas) > 1:
        raise ErroContato("Há mais de uma unidade com esse nome nesta associação; peça ajuda à equipe")
    return achadas[0]


def upsert_contato(dados, usuario, simular=False):
    """
    Cria ou atualiza o contato pela chave (e-mail + unidade + função), então repetir a importação não duplica. Só
    sobrescreve nome/telefone/tipo com valores preenchidos. Devolve "criar", "atualizar" ou "sem_alteracao".
    Com simular=True só diz o que aconteceria (a prévia); sem simular, grava.
    """
    limpo = validar_pessoa({**dados, "tipo": _tipo_da_planilha(dados.get("tipo"))})
    unidade = _unidade_da_planilha(dados)
    status = Vinculo.INATIVO if c.normalizar(dados.get("status")) == "inativo" else Vinculo.ATIVO
    nome_funcao = c.texto(dados.get("funcao"))
    if not nome_funcao:
        raise ErroContato("Função é obrigatória")

    pessoa = Pessoa.objects.filter(email=limpo["email"]).first()
    funcao = Funcao.objects.filter(nome_busca=c.normalizar(nome_funcao)).first()
    vinculo = Vinculo.objects.filter(pessoa=pessoa, unidade=unidade, funcao=funcao).first() if pessoa and funcao else None
    mudancas = {k: limpo[k] for k in ("nome", "telefone", "tipo")
                if pessoa and limpo[k] and str(getattr(pessoa, k) or "") != str(limpo[k])}
    if pessoa and vinculo:
        resultado = "atualizar" if (mudancas or vinculo.status != status) else "sem_alteracao"
    else:
        resultado = "criar"
    if simular or resultado == "sem_alteracao":
        return resultado

    with transaction.atomic():
        if pessoa is None:
            pessoa = Pessoa.objects.create(**limpo, nome_busca=c.normalizar(limpo["nome"]), atualizado_por=usuario)
            registrar(usuario, "INCLUSÃO", "pessoa", pessoa.id, "registro completo", "", json.dumps(
                {k: limpo[k] for k in ("nome", "email", "telefone", "tipo")}, ensure_ascii=False))
        elif mudancas:
            antes = {k: getattr(pessoa, k) for k in mudancas}
            for campo, valor in mudancas.items():
                setattr(pessoa, campo, valor)
            if "nome" in mudancas:
                pessoa.nome_busca = c.normalizar(mudancas["nome"])
            pessoa.versao, pessoa.atualizado_por = pessoa.versao + 1, usuario
            pessoa.save()
            _registrar_diferencas(usuario, "pessoa", pessoa, antes, mudancas)
        funcao, _ = obter_funcao(nome_funcao)
        vinculo = Vinculo.objects.filter(pessoa=pessoa, unidade=unidade, funcao=funcao).first()
        if vinculo is None:
            vinculo = Vinculo.objects.create(pessoa=pessoa, unidade=unidade, funcao=funcao, status=status, atualizado_por=usuario)
            registrar(usuario, "INCLUSÃO", "vinculo", vinculo.id, "registro completo", "", json.dumps(
                {"unidade": unidade.nome, "funcao": funcao.nome, "status": status}, ensure_ascii=False))
        elif vinculo.status != status:
            antes_status, vinculo.status = vinculo.status, status
            vinculo.versao, vinculo.atualizado_por = vinculo.versao + 1, usuario
            vinculo.save()
            registrar(usuario, "INATIVAÇÃO" if status == Vinculo.INATIVO else "REATIVAÇÃO", "vinculo", vinculo.id,
                      "status", antes_status, status)
        sincronizar_envio(vinculo, usuario)
    return resultado


# --- consulta -------------------------------------------------------------------------------------------------------

def filtrar_vinculos(filtros):
    """
    QuerySet de Vinculo conforme a tela (q, uniao, empresa, unidade, funcao, status, tipo, multiplos). Cada linha da
    tabela é a pessoa em UMA unidade (como na planilha antiga), ordenada por união, associação, unidade e nome.
    """
    qs = Vinculo.objects.select_related("pessoa", "pessoa__atualizado_por", "unidade", "unidade__uniao", "funcao", "atualizado_por")
    q = c.texto(filtros.get("q"))
    if q:
        qs = qs.filter(Q(pessoa__nome_busca__contains=c.normalizar(q)) | Q(pessoa__email__icontains=q.lower())
                       | Q(unidade__nome_busca__contains=nome_busca(q)))
    if filtros.get("uniao"):
        codigos = list(Empresa.objects.filter(uniao_id=filtros["uniao"]).values_list("codigo", flat=True))
        qs = qs.filter(Q(unidade__uniao_id=filtros["uniao"]) | Q(unidade__uniao__isnull=True, unidade__empresa_codigo__in=codigos))
    if filtros.get("empresa"):
        qs = qs.filter(unidade__empresa_codigo=filtros["empresa"])
    if filtros.get("unidade"):
        qs = qs.filter(unidade_id=filtros["unidade"])
    if filtros.get("funcao"):
        qs = qs.filter(funcao_id=filtros["funcao"])
    if filtros.get("tipo") in (Pessoa.PESSOAL, Pessoa.GENERICO):
        qs = qs.filter(pessoa__tipo=filtros["tipo"])
    status = filtros.get("status") or "ATIVO"  # como no script: a busca mostra os ativos, a menos que peçam outro
    if status == "ATIVO":
        qs = qs.filter(status=Vinculo.ATIVO, pessoa__ativa=True)
    elif status == "INATIVO":
        qs = qs.filter(Q(status=Vinculo.INATIVO) | Q(pessoa__ativa=False))
    if str(filtros.get("multiplos")) in ("1", "true", "True"):  # responsáveis por mais de um local
        varios = (Pessoa.objects.annotate(n=Count("vinculos", filter=Q(vinculos__status=Vinculo.ATIVO)))
                  .filter(n__gt=1).values("id"))
        qs = qs.filter(pessoa_id__in=varios)
    empresa = Empresa.objects.filter(codigo=OuterRef("unidade__empresa_codigo"))
    return (qs.annotate(_uniao=Coalesce("unidade__uniao__nome", Subquery(empresa.values("uniao__nome")[:1]), output_field=CharField()),
                        _empresa=Subquery(empresa.values("nome")[:1]))
            .order_by("_uniao", "_empresa", "unidade__nome_busca", "pessoa__nome_busca", "id"))


def _uniao_da_unidade(unidade, empresa):
    """Nome da união da unidade; sem união própria, vale a da empresa (associação)."""
    if unidade.uniao_id:
        return unidade.uniao.nome
    return empresa.uniao.nome if empresa and empresa.uniao else ""


def hierarquia_unidades():
    """[(união, associação, unidade)] das unidades ativas, ordenadas. Sem união definida: '(Sem união)'."""
    empresas = {e.codigo: e for e in Empresa.objects.select_related("uniao")}
    linhas = [(_uniao_da_unidade(u, empresas[u.empresa_codigo]) or SEM_UNIAO, empresas[u.empresa_codigo].nome, u.nome)
              for u in Unidade.objects.filter(ativa=True).select_related("uniao") if u.empresa_codigo in empresas]
    return sorted(set(linhas))


def serializar_linhas(vinculos):
    """Linhas da tabela: contato + unidade + função, com a pessoa dentro (editar a pessoa vale para todos os locais)."""
    vinculos = list(vinculos)
    empresas = {e.codigo: e for e in Empresa.objects.select_related("uniao")}
    ativos = dict(Vinculo.objects.filter(pessoa_id__in={v.pessoa_id for v in vinculos}, status=Vinculo.ATIVO)
                  .values_list("pessoa_id").annotate(n=Count("id")))
    saida = []
    for v in vinculos:
        p, e = v.pessoa, empresas.get(v.unidade.empresa_codigo)
        autor = v.atualizado_por if v.atualizado_em >= p.atualizado_em else p.atualizado_por
        saida.append({
            "id": v.id, "versao": v.versao, "funcao": v.funcao.nome, "funcao_id": v.funcao_id,
            "status": Vinculo.INATIVO if not p.ativa else v.status,
            "unidade_id": v.unidade_id, "unidade_codigo": v.unidade.codigo, "unidade_nome": v.unidade.nome, "cnpj": v.unidade.cnpj,
            "empresa_codigo": v.unidade.empresa_codigo, "empresa_nome": e.nome if e else "",
            "uniao": _uniao_da_unidade(v.unidade, e),
            "outros_locais": max(ativos.get(p.id, 0) - (1 if v.status == Vinculo.ATIVO else 0), 0),
            "atualizado_em": max(v.atualizado_em, p.atualizado_em).isoformat(),
            "atualizado_por": (autor.get_full_name() or autor.username) if autor else "",
            "pessoa": {"id": p.id, "nome": p.nome, "email": p.email, "telefone": p.telefone, "tipo": p.tipo,
                       "ativa": p.ativa, "versao": p.versao},
        })
    return saida


def serializar_pessoas(pessoas):
    """Dicts prontos para a API, com os vínculos de cada pessoa (as sedes como etiquetas na tela)."""
    pessoas = list(pessoas)
    vinculos = defaultdict(list)
    for v in (Vinculo.objects.filter(pessoa__in=pessoas).select_related("unidade", "funcao").order_by("unidade__nome")):
        vinculos[v.pessoa_id].append(v)
    empresas = {e.codigo: e for e in Empresa.objects.select_related("uniao")}
    saida = []
    for p in pessoas:
        saida.append({
            "id": p.id, "nome": p.nome, "email": p.email, "telefone": p.telefone, "tipo": p.tipo, "ativa": p.ativa,
            "versao": p.versao, "atualizado_em": p.atualizado_em.isoformat(),
            "atualizado_por": (p.atualizado_por.get_full_name() or p.atualizado_por.username) if p.atualizado_por else "",
            "vinculos": [{
                "id": v.id, "versao": v.versao, "status": v.status, "funcao": v.funcao.nome, "funcao_id": v.funcao_id,
                "unidade_id": v.unidade_id, "unidade_codigo": v.unidade.codigo, "unidade_nome": v.unidade.nome,
                "cnpj": v.unidade.cnpj, "empresa_codigo": v.unidade.empresa_codigo,
                "empresa_nome": empresas[v.unidade.empresa_codigo].nome if v.unidade.empresa_codigo in empresas else "",
                "uniao": (empresas[v.unidade.empresa_codigo].uniao.nome
                          if v.unidade.empresa_codigo in empresas and empresas[v.unidade.empresa_codigo].uniao else ""),
            } for v in vinculos[p.id]],
        })
    return saida


def historico(pessoa_id, limite=200):
    ids = list(Vinculo.objects.filter(pessoa_id=pessoa_id).values_list("id", flat=True))
    logs = (LogContato.objects.filter(Q(objeto="pessoa", objeto_id=pessoa_id) | Q(objeto="vinculo", objeto_id__in=ids))
            .select_related("usuario")[:limite])
    return [{"id": l.id, "data": l.data.isoformat(), "usuario": (l.usuario.get_full_name() or l.usuario.username) if l.usuario else "sistema",
             "acao": l.acao, "objeto": l.objeto, "campo": l.campo, "de": l.valor_anterior, "para": l.valor_novo} for l in logs]


def opcoes():
    """Listas para os selects em cascata (União > Associação > Unidade) e as funções. `uniao_id` da unidade já considera a da empresa."""
    da_empresa = dict(Empresa.objects.values_list("codigo", "uniao_id"))
    unidades = list(Unidade.objects.filter(ativa=True).order_by("nome").values("id", "codigo", "nome", "empresa_codigo", "cnpj", "uniao_id"))
    for u in unidades:
        u["uniao_id"] = u["uniao_id"] or da_empresa.get(u["empresa_codigo"])
    return {
        "unioes": list(Uniao.objects.values("id", "nome")),
        "associacoes": list(Empresa.objects.filter(ativo=True).order_by("nome").values("codigo", "nome", "uniao_id")),
        "unidades": unidades,
        "funcoes": list(Funcao.objects.values("id", "nome")),
    }


def criar_funcao(nome):
    funcao, criada = obter_funcao(nome)
    return {"id": funcao.id, "nome": funcao.nome, "criada": criada}


def criar_uniao(nome):
    nome = c.texto(nome).upper()  # união nova em MAIÚSCULAS, como no script
    if not nome:
        raise ErroContato("Informe o nome da união")
    uniao, criada = Uniao.objects.get_or_create(nome_busca=c.normalizar(nome), defaults={"nome": nome})
    return {"id": uniao.id, "nome": uniao.nome, "criada": criada}


def definir_uniao_da_empresa(empresa_codigo, uniao_id, usuario=None):
    empresa = Empresa.objects.filter(codigo=empresa_codigo).first()
    uniao = Uniao.objects.filter(pk=uniao_id).first() if uniao_id else None
    if not empresa or (uniao_id and not uniao):
        raise NaoEncontrado("Associação ou união não encontrada")
    empresa.uniao = uniao
    empresa.save(update_fields=["uniao"])
    return {"codigo": empresa.codigo, "uniao_id": uniao.id if uniao else None}
