from django.contrib.auth.models import User
from django.test import TestCase
from rest_framework.test import APIClient

from .models import Empresa
from .views import acesso_empresa, empresas_do_usuario, todas_do_usuario


class EmpresasForaDasTelasGeraisTests(TestCase):
    """Teste/base e inativas: fora dos totais e listas gerais, mas consultáveis quando escolhidas."""

    def setUp(self):
        self.normal = Empresa.objects.create(codigo="1", nome="AX1", ativo=True)
        self.teste = Empresa.objects.create(codigo="2", nome="EMPRESA TESTE", ativo=True, fora_das_telas_gerais=True)
        self.base = Empresa.objects.create(codigo="3", nome="EMPRESA BASE - GHE", ativo=True, fora_das_telas_gerais=True)
        self.inativa = Empresa.objects.create(codigo="4", nome="Antiga", ativo=False)
        self.usuario = User.objects.create_superuser("adm", password="x")
        self.cli = APIClient()
        self.cli.force_authenticate(self.usuario)

    def test_telas_gerais_so_veem_empresas_normais(self):
        self.assertEqual(list(empresas_do_usuario(self.usuario).values_list("codigo", flat=True)), ["1"])

    def test_consulta_individual_enxerga_todas(self):
        self.assertEqual(set(todas_do_usuario(self.usuario).values_list("codigo", flat=True)), {"1", "2", "3"})
        for codigo in ("2", "3"):
            self.assertEqual(acesso_empresa(self.usuario, codigo), ("inteira", None))
        self.assertEqual(acesso_empresa(self.usuario, "4"), (None, None))  # inativa não aparece em lugar nenhum

    def test_seletor_lista_todas_identificando_as_de_fora(self):
        nomes = {e["codigo"]: e["nome"] for e in self.cli.get("/api/empresas/").json()["empresas"]}
        self.assertEqual(nomes["1"], "AX1")
        self.assertIn("fora dos totais", nomes["2"])
        self.assertIn("fora dos totais", nomes["3"])
        self.assertNotIn("4", nomes)

    def test_painel_de_adocao_geral_nao_traz_as_de_fora(self):
        codigos = [e["codigo"] for e in self.cli.get("/api/adocao/").json()["empresas"]]
        self.assertEqual(codigos, ["1"])

    def test_adocao_da_empresa_de_teste_abre_quando_escolhida(self):
        self.assertEqual(self.cli.get("/api/adocao/2/").status_code, 200)
        self.assertEqual(self.cli.get("/api/adocao/4/").status_code, 404)
