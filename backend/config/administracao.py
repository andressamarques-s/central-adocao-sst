"""
Aparência da Administração (/admin): título do sistema, telas em português e a página inicial separada por assunto.
"""
from django.contrib import admin
from django.utils import translation

# Seções da página inicial: primeiro o que se usa, depois o que só se consulta. Modelo que não estiver aqui vai para "Outros".
SECOES = [
    ("Do dia a dia", ["User", "PerfilPermissoes", "Carteira", "Instituicao", "Treinamento", "Uniao", "CampoInstitucional", "PessoaAsana"]),
    ("Vem do SOC", ["Empresa", "Unidade", "UsuarioSoc"]),
    ("Histórico", ["EnvioConvocacao", "EnvioConciliacao", "EnvioPresenca", "ExecucaoSincronizacao", "Foto", "AccessAttempt"]),
    ("Técnico", ["Modulo", "DispensaTreinamento"]),
]

# A frase no topo de cada lista (config/templates/admin/change_list.html)
EXPLICACOES = {
    "User": "Quem entra no sistema, se é equipe ou cliente e o que pode ver.",
    "PerfilPermissoes": "Conjuntos de telas prontos para usar em vários usuários.",
    "Carteira": "Cada dupla e as empresas ou unidades que ela acompanha.",
    "Instituicao": "A lista de quem conta no painel de implantação a partir de 2027.",
    "PessoaAsana": "Quem realiza treinamento: o e-mail no Asana e o projeto de atividades onde o cartão também aparece.",
    "Treinamento": "Os treinamentos e se são obrigatórios em hospital ou sede. Para aposentar um, desative.",
    "Uniao": "Os nomes das uniões, que o SOC não tem. Dá para renomear, não para excluir.",
    "CampoInstitucional": "Associações e missões: a união de cada uma e quem recebe o e-mail de presença.",
    "Empresa": "Vêm do SOC. Aqui se ajusta o tipo, os módulos aplicáveis, a união e se fica fora das telas gerais. "
               "Nome e CNPJ voltam ao do SOC na próxima leitura.",
    "Unidade": "Vêm do SOC. Aqui se ajusta só a união; o resto volta ao do SOC na próxima leitura.",
    "UsuarioSoc": "Quem tem login no SOC, lido de lá. Não precisa mexer.",
    "EnvioConvocacao": "Os e-mails de convocação que saíram. Só para consulta.",
    "EnvioConciliacao": "Os e-mails da conciliação de vidas que saíram. Só para consulta.",
    "EnvioPresenca": "Os e-mails de presença que saíram. Só para consulta.",
    "ExecucaoSincronizacao": "Cada leitura do SOC e os erros que deram. Só para consulta.",
    "Foto": "Versões antigas do que veio do SOC. Tem dado pessoal: abra só quando precisar.",
    "AccessAttempt": "Quem errou a senha. Excluir o registro desbloqueia a pessoa.",
    "Modulo": "A ligação com o SOC (Exporta Dados). Mexer aqui pode parar a atualização.",
    "DispensaTreinamento": 'O "Não se aplica" de cada unidade. Para marcar, use a tela Registrar treinamento.',
}


class AdministracaoCentral(admin.AdminSite):
    site_header = "Central de Homologações"
    site_title = "Central de Homologações"
    index_title = "Administração"

    def each_context(self, request):
        contexto = super().each_context(request)
        pagina = getattr(request.resolver_match, "url_name", "") or ""
        if pagina.endswith("_changelist"):
            modelo = pagina.removesuffix("_changelist").split("_", 1)[-1]
            contexto["explicacao"] = next((texto for nome, texto in EXPLICACOES.items() if nome.lower() == modelo), "")
        return contexto

    def get_app_list(self, request, app_label=None):
        original = super().get_app_list(request, app_label)
        if app_label:  # páginas de um app só (e a trilha de navegação) continuam como no Django
            return original
        modelos = {m["object_name"]: m for app in original for m in app["models"]}
        secoes = []
        for numero, (titulo, nomes) in enumerate(SECOES):
            itens = [modelos.pop(n) for n in nomes if n in modelos]
            if itens:
                secoes.append(self._secao(titulo, f"secao-{numero}", itens))
        if modelos:
            secoes.append(self._secao("Outros", "outros", list(modelos.values())))
        return secoes

    def _secao(self, titulo, chave, modelos):
        return {"name": titulo, "app_label": chave, "app_url": "#", "has_module_perms": True, "models": modelos}


class AdministracaoEmPortugues:
    """Só o /admin muda de idioma. O resto do sistema (relatórios, formatação de números) continua como estava."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if not request.path_info.startswith("/admin/"):
            return self.get_response(request)
        with translation.override("pt-br"):
            request.LANGUAGE_CODE = "pt-br"
            return self.get_response(request)
