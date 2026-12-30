"""
Telas e ações liberadas para cada usuário.

O cadastro do usuário (PerfilAcesso) define QUAIS empresas/unidades a pessoa vê. EM QUAIS TELAS, e o que pode fazer
nelas, vem do perfil de acesso escolhido (PerfilPermissoes) ou, sem perfil, das permissões individuais. Cadastros de
antes dos perfis continuam com a lista antiga (`telas`). Sem perfil e sem nada marcado, a pessoa não vê tela
nenhuma (a migração 0050 gravou nos cadastros antigos o que eles viam). Superusuário vê todas. A regra das telas vale
no menu e no roteador do frontend e também na API (permissão TelaPermitida): abrir o endereço direto não fura o
bloqueio. As ações (consulta, inclusão, alteração, exclusão e exportação) também são conferidas pela API.
Envio de e-mail e de avisos no sino são liberados pessoa por pessoa (PerfilAcesso.pode_enviar_email e
pode_enviar_avisos), nunca pelo perfil.
"""
from rest_framework.permissions import BasePermission

# (chave, rótulo) na ordem do menu. "adocao" inclui as páginas de empresa e de unidade.
TELAS = [
    ("inicio", "Início"),
    ("adocao", "Adoção dos módulos (inclui as páginas de empresa e de unidade)"),
    ("relatorio", "Relatório de adoção"),
    ("registro_treinamento", "Registrar treinamento (só a equipe)"),
    ("consulta_treinamentos", "Consultar treinamentos (só a equipe)"),
    ("presenca_painel", "Painel de presença: planilha do Suporte (só a equipe)"),
    ("presenca_relatorio", "Relatório de presença em treinamentos (só a equipe)"),
    ("ficha_unidade", "Ficha de homologação da unidade (só a equipe)"),
    ("vidas", "Vidas ativas"),
    ("implantacao", "Implantação e suporte"),
    ("exames", "Exames"),
    ("convocacao", "Convocação de exames"),
    ("envio_convocacao", "Envio da convocação por e-mail (só a equipe)"),
    ("in_company", "Exames in company (só a equipe)"),
    ("epi", "EPI"),
    ("riscos", "Riscos por unidade (só a equipe)"),
    ("questionarios", "Questionários"),
    ("gestao_questionarios", "Questionários: acompanhamento (só a equipe)"),
    ("treinamentos", "Treinamentos SOC"),
    ("usuarios", "Usuários do SOC (só a equipe)"),
    ("contatos", "Contatos das unidades (só a equipe)"),
    ("certificacao", "Certificação Geral (certificado individual, coletivos e declaração de curso)"),
    ("atestados", "Atestados (dado de saúde)"),
]
CHAVES = [c for c, _ in TELAS]
# Telas novas: ninguém ganha sozinho, nem os cadastros antigos que veem "todas".
# Só abrem para o administrador e para quem tiver a tela marcada no perfil ou no próprio cadastro.
SOB_LIBERACAO = {"gestao_questionarios", "registro_treinamento", "consulta_treinamentos", "ficha_unidade", "riscos", "presenca_painel", "presenca_relatorio"}

# Área de quem registra o acompanhamento da homologação: vem do perfil ou do cadastro da pessoa
AREAS_ATUACAO = [("suporte", "Suporte"), ("tecnico", "Segurança do Trabalho"), ("enfermeira", "Enfermagem do Trabalho"),
                 ("analista", "Riscos Psicossociais")]

# Grupos que davam o papel em Contatos antes dos perfis
GRUPO_EDITOR, GRUPO_ADMIN = "Contatos - Editor", "Contatos - Administrador"


def permissoes_do_usuario(usuario):
    """
    {tela: [ações]} do usuário. Vale o perfil escolhido; sem perfil, as permissões individuais; sem nenhum dos dois
    (cadastros de antes dos perfis), as telas da lista antiga, com todas as ações (em Contatos, quem não era Editor
    nem Administrador só consulta e exporta). Nada marcado, ou sem cadastro de acesso = nenhuma tela.
    Superusuário pode tudo.
    """
    if not usuario or not usuario.is_authenticated:
        return {}
    acesso = getattr(usuario, "perfil_acesso", None)
    if usuario.is_superuser:
        antigas = set(CHAVES)
    elif not acesso:
        return {}
    elif acesso.perfil_permissoes:
        return acesso.perfil_permissoes.permissoes
    elif acesso.permissoes:
        return acesso.permissoes
    else:
        antigas = set(acesso.telas or [])  # lista antiga; vazia = nenhuma
    permissoes = {tela: acoes_da_tela(tela) for tela in CHAVES if tela in antigas}
    if "contatos" in permissoes and not usuario.is_superuser:
        if not usuario.groups.filter(name__in=[GRUPO_EDITOR, GRUPO_ADMIN]).exists():
            permissoes["contatos"] = [CONSULTA, EXPORTAR]
    if "consulta_treinamentos" in permissoes and not usuario.is_superuser:
        # Salvar o painel para todos só com a caixa marcada no perfil ou no cadastro
        permissoes["consulta_treinamentos"] = [a for a in permissoes["consulta_treinamentos"] if a != ALTERACAO]
    return permissoes


def telas_do_usuario(usuario):
    """Chaves das telas liberadas, na ordem do menu."""
    permissoes = permissoes_do_usuario(usuario)
    return [c for c in CHAVES if c in permissoes]


def area_do_usuario(usuario):
    """Chave de AREAS_ATUACAO, ou "" quando não definida. A marcada na pessoa vale sobre a do perfil dela."""
    acesso = getattr(usuario, "perfil_acesso", None) if usuario and usuario.is_authenticated else None
    if not acesso:
        return ""
    return acesso.area or (acesso.perfil_permissoes.area if acesso.perfil_permissoes else "")


def pode_enviar_email(usuario):
    """Os e-mails levam anexos com CPF: só a equipe, e só quem foi liberado no próprio cadastro."""
    if not usuario or not usuario.is_authenticated:
        return False
    acesso = getattr(usuario, "perfil_acesso", None)
    return bool(usuario.is_superuser or (acesso and acesso.todas_empresas and acesso.pode_enviar_email))


def pode_enviar_avisos(usuario):
    """Recado no sino pode chegar a clientes: só a equipe, e só quem foi liberado no próprio cadastro."""
    if not usuario or not usuario.is_authenticated:
        return False
    acesso = getattr(usuario, "perfil_acesso", None)
    return bool(usuario.is_superuser or (acesso and acesso.todas_empresas and acesso.pode_enviar_avisos))


# Ações de um perfil, no conceito do SOC. "Sem acesso" não é uma ação: é a tela não ter nada marcado.
CONSULTA, INCLUSAO, ALTERACAO, EXCLUSAO, EXPORTAR = "consulta", "inclusao", "alteracao", "exclusao", "exportar"
ACOES = [(CONSULTA, "Consulta"), (INCLUSAO, "Inclusão"), (ALTERACAO, "Alteração"), (EXCLUSAO, "Exclusão"),
         (EXPORTAR, "Exportar")]
ENVIAR_EMAIL = "enviar_email"  # não é caixa do perfil: ver pode_enviar_email

# O que existe para fazer em cada tela. A tela que não aparece aqui só tem Consulta.
ACOES_DA_TELA = {
    "adocao": [CONSULTA, ALTERACAO],
    "relatorio": [CONSULTA, EXPORTAR],
    "registro_treinamento": [CONSULTA, INCLUSAO],
    # Alteração = salvar os gráficos do painel para todos. Exclusão = cancelar o registro (nada é apagado)
    "consulta_treinamentos": [CONSULTA, ALTERACAO, EXCLUSAO, EXPORTAR],
    "ficha_unidade": [CONSULTA, INCLUSAO, EXCLUSAO],
    "riscos": [CONSULTA, EXPORTAR],  # Exportar = planilha com o nome de quem está no cargo
    "presenca_painel": [CONSULTA, ALTERACAO],  # Alteração = botão "Sincronizar dados" (relê a planilha do Suporte agora)
    "presenca_relatorio": [CONSULTA, EXPORTAR],  # Exportar = gerar/baixar o PDF; enviar e-mail é liberado em cada cadastro
    "vidas": [CONSULTA, INCLUSAO, EXCLUSAO, EXPORTAR],
    "implantacao": [CONSULTA, ALTERACAO],
    "exames": [CONSULTA, EXPORTAR],
    "convocacao": [CONSULTA, INCLUSAO, EXCLUSAO, EXPORTAR],
    "envio_convocacao": [CONSULTA, INCLUSAO, EXCLUSAO, EXPORTAR],
    "in_company": [CONSULTA, INCLUSAO, EXCLUSAO, EXPORTAR],
    "questionarios": [CONSULTA, EXPORTAR],
    "gestao_questionarios": [CONSULTA, INCLUSAO, ALTERACAO, EXCLUSAO],
    "usuarios": [CONSULTA, EXPORTAR],
    "contatos": [CONSULTA, INCLUSAO, ALTERACAO, EXPORTAR],  # contato não se apaga: só se inativa (Alteração)
    "certificacao": [CONSULTA, INCLUSAO, ALTERACAO, EXCLUSAO, EXPORTAR],  # Exportar = emitir certificado ou declaração
}


def acoes_da_tela(tela):
    return ACOES_DA_TELA.get(tela, [CONSULTA])


def limpar_permissoes(permissoes):
    """
    {tela: [ações]} do jeito que vai para o banco: só telas e ações que existem, na ordem padrão, e com Consulta junto
    de qualquer outra ação. Tela sem nada marcado fica de fora, ou seja, sem acesso.
    """
    limpo = {}
    for tela in CHAVES:
        marcadas = set((permissoes or {}).get(tela, [])) & set(acoes_da_tela(tela))
        if marcadas:
            marcadas.add(CONSULTA)
            limpo[tela] = [a for a in acoes_da_tela(tela) if a in marcadas]
    # O acompanhamento de questionários fica dentro da tela Questionários: sozinho não abriria nada
    if "gestao_questionarios" in limpo and "questionarios" not in limpo:
        limpo["questionarios"] = [CONSULTA]
        limpo = {tela: limpo[tela] for tela in CHAVES if tela in limpo}
    return limpo


# Sem aviso da view, a ação é a do método do pedido
ACAO_DO_METODO = {"POST": INCLUSAO, "PUT": ALTERACAO, "PATCH": ALTERACAO, "DELETE": EXCLUSAO}


def acao_do_pedido(request, view):
    """O que o pedido faz. A view avisa com `acoes = {"post": ...}` ou, se depender do pedido, `acao_necessaria`."""
    if hasattr(view, "acao_necessaria"):
        return view.acao_necessaria(request)
    metodo = "GET" if request.method == "HEAD" else request.method  # o HEAD roda o mesmo código do GET
    return getattr(view, "acoes", {}).get(metodo.lower()) or ACAO_DO_METODO.get(metodo, CONSULTA)


def recusa(mensagem):
    """Corpo do 403 de uma ação não liberada. O site mostra a mensagem em vez de achar que a sessão venceu."""
    return {"erro": mensagem, "sem_permissao": True}


class TelaPermitida(BasePermission):
    """A view declara `tela = "exames"` (por exemplo); sem `tela`, não restringe."""

    message = "Esta tela não está liberada para o seu perfil de acesso."

    def has_permission(self, request, view):
        tela = getattr(view, "tela", None)
        if tela is None:
            return True
        liberadas = permissoes_do_usuario(request.user).get(tela)
        if liberadas is None:
            return False
        if not hasattr(view, request.method.lower()):
            return True  # método que a view não tem: segue para a resposta 405, nada é executado
        acao = acao_do_pedido(request, view)
        if acao == ENVIAR_EMAIL:
            self.message = recusa("Seu cadastro não está liberado para enviar e-mails pelo sistema.")
            return pode_enviar_email(request.user)
        self.message = recusa(f"Seu acesso a esta tela não inclui {dict(ACOES)[acao]}.")
        return acao in liberadas
