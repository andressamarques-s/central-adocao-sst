"""
Rotas: /admin (cadastros e perfis de acesso), /api (dados da interface) e o resto vai para o
Vue já compilado (frontend/dist) - as rotas da interface são resolvidas no navegador.
"""
from django.conf import settings
from django.contrib import admin
from django.http import HttpResponse
from django.urls import include, path, re_path


def interface(request):
    index = settings.FRONTEND_DIST / "index.html"
    if not index.exists():
        return HttpResponse("Interface ainda não compilada: rode `npm run build` na pasta frontend "
                            "(ou use `npm run dev` durante o desenvolvimento).", status=503)
    return HttpResponse(index.read_text(encoding="utf-8"))


urlpatterns = [
    path('admin/', admin.site.urls),
    path('api/', include('core.urls')),
    re_path(r'^(?!api/|admin/|static/).*$', interface),
]
