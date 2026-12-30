"""Enquanto a troca da senha estiver pendente, o servidor só atende o necessário para trocar."""
from django.http import JsonResponse
from django.shortcuts import redirect

LIBERADOS = {"/api/sessao/", "/api/login/", "/api/logout/", "/api/trocar-senha/", "/admin/logout/"}


class ExigirTrocaDeSenha:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        caminho = request.path_info
        if caminho.startswith(("/api/", "/admin/")) and caminho not in LIBERADOS:
            perfil = getattr(request.user, "perfil_acesso", None)
            if perfil and perfil.trocar_senha:
                if caminho.startswith("/api/"):
                    # 423 e não 403: a interface entende 401 e 403 como "não está logado"
                    return JsonResponse({"erro": "Crie uma senha nova para continuar", "trocar_senha": True}, status=423)
                return redirect("/trocar-senha")
        return self.get_response(request)