import io
from datetime import timedelta

import openpyxl
from django.contrib.auth.models import User
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from core.models import Empresa, PerfilAcesso, Questionario, Unidade

URL = "/api/questionarios/exportar/"


class ExportarQuestionariosTests(TestCase):
    def setUp(self):
        agora, hoje = timezone.now(), timezone.localdate()
        self.periodo = {"inicio": str(hoje - timedelta(days=365)), "fim": str(hoje)}
        self.a = Empresa.objects.create(codigo="1", nome="Empresa ficticia A")
        Empresa.objects.create(codigo="2", nome="Empresa ficticia B")
        self.centro = Unidade.objects.create(empresa_codigo="1", codigo="10", nome="Centro", nome_busca="CENTRO")
        Unidade.objects.create(empresa_codigo="1", codigo="11", nome="Norte", nome_busca="NORTE")

        def criar(empresa, codigo, nome, inicio, fim, **extra):
            Questionario.objects.create(empresa_codigo=empresa, codigo=codigo, nome=nome, data_inicio=inicio, data_fim=fim,
                                        primeira_vez_visto=agora, atualizado_em=agora, **extra)

        criar("1", "100", "=1+1", hoje - timedelta(days=30), hoje + timedelta(days=30), publico_alvo=[{"unidade": "Centro"}],
              anonimo=True, links_gerados=10, links_respondidos=4, links_pendentes=6, detalhado_em=agora)
        criar("1", "101", "Clima do Norte", hoje - timedelta(days=200), hoje - timedelta(days=100),
              publico_alvo=[{"unidade": "Norte"}], links_gerados=20, links_respondidos=20, links_pendentes=0)
        criar("2", "200", "Riscos B", hoje - timedelta(days=10), None, todos_funcionarios=True, links_gerados=5)
        criar("1", "102", "Antigo", hoje - timedelta(days=900), hoje - timedelta(days=800), links_gerados=99)
        self.equipe = self.cliente(User.objects.create_superuser("adm", password="x"))

    def cliente(self, usuario):
        cli = APIClient()
        cli.force_authenticate(usuario)
        return cli

    def pessoa(self, nome, telas, empresas=(), unidades=()):
        usuario = User.objects.create_user(nome, password="x")
        perfil = PerfilAcesso.objects.create(usuario=usuario, telas=list(telas))
        perfil.empresas.set(empresas)
        perfil.unidades.set(unidades)
        return self.cliente(usuario)

    def baixar(self, cli=None, **busca):
        return (cli or self.equipe).get(URL, {**self.periodo, **busca})

    def abas(self, resposta):
        self.assertEqual(resposta.status_code, 200)
        return openpyxl.load_workbook(io.BytesIO(resposta.content))

    def codigos(self, resposta):
        aba = self.abas(resposta)["Questionários"]
        return sorted(aba.cell(i, 2).value for i in range(2, aba.max_row + 1))

    def test_mesmos_numeros_da_tela(self):
        r = self.baixar()
        self.assertIn("spreadsheetml", r["Content-Type"])
        self.assertIn("questionarios_", r["Content-Disposition"])
        tela = self.equipe.get("/api/questionarios/", self.periodo).json()
        self.assertEqual(self.codigos(r), sorted(q["codigo"] for q in tela["questionarios"]))
        self.assertEqual(self.codigos(r), ["100", "101", "200"])  # o de fora do período não entra
        resumo = self.abas(r)["Resumo por empresa"]
        linhas = [[c.value for c in linha] for linha in resumo.iter_rows(min_row=2)]
        self.assertEqual([l[:4] for l in linhas[:-1]],
                         [[e["empresa"], e["questionarios"], e["gerados"], e["respondidos"]] for e in tela["por_empresa"]])
        self.assertEqual(linhas[-1][:4], ["Total", 3, tela["indicadores"]["gerados"], tela["indicadores"]["respondidos"]])

    def test_filtros_da_tela(self):
        self.assertEqual(self.codigos(self.baixar(empresa="1")), ["100", "101"])
        self.assertEqual(self.codigos(self.baixar(empresa="1", unidade="10")), ["100"])
        self.assertEqual(self.codigos(self.baixar(situacao="ENCERRADO")), ["101"])
        self.assertEqual(self.codigos(self.baixar(busca="  clima ")), ["101"])
        self.assertEqual(self.codigos(self.baixar(busca="ficticia b")), ["200"])
        self.assertEqual(self.codigos(self.baixar(busca="norte", situacao="EM ANDAMENTO")), [])
        total = [c.value for c in self.abas(self.baixar(situacao="ENCERRADO"))["Resumo por empresa"][3]]
        self.assertEqual(total[:4], ["Total", 1, 20, 20])

    def test_filtros_das_colunas(self):
        """"=" é o escolhido na lista (igual) e "~" o digitado (contém, sem diferenciar acento)."""
        self.assertEqual(self.codigos(self.baixar(f_codigo="=101")), ["101"])
        self.assertEqual(self.codigos(self.baixar(f_codigo="~10")), ["100", "101"])
        self.assertEqual(self.codigos(self.baixar(f_codigo="=10")), [])
        self.assertEqual(self.codigos(self.baixar(f_empresa="~ficticia b")), ["200"])
        sobre = self.abas(self.baixar(f_codigo="=101"))["Sobre"]
        self.assertIn(("Código", "101"), [(l[0].value, l[1].value) for l in sobre.iter_rows()])

    def test_filtros_de_faixa_numero_e_data(self):
        """Colunas de número e de data levam ">=" e "<=" (juntos por ";"); linha sem valor não passa."""
        self.assertEqual(self.codigos(self.baixar(f_gerados=">=10")), ["100", "101"])
        self.assertEqual(self.codigos(self.baixar(f_gerados="<=10")), ["100", "200"])
        self.assertEqual(self.codigos(self.baixar(f_gerados=">=5;<=10")), ["100", "200"])
        self.assertEqual(self.codigos(self.baixar(f_respondidos="<=4")), ["100", "200"])
        self.assertEqual(self.codigos(self.baixar(f_pendentes=">=1")), ["100"])
        # "200" não tem data de fim: nenhum filtro de fim o deixa passar
        self.assertEqual(self.codigos(self.baixar(f_fim=">=2000-01-01")), ["100", "101"])
        hoje = timezone.localdate()
        self.assertEqual(self.codigos(self.baixar(f_inicio=f"<={hoje - timedelta(days=150)}")), ["101"])
        sobre = self.abas(self.baixar(f_gerados=">=5;<=10"))["Sobre"]
        self.assertIn(("Enviados", "de 5 até 10"), [(l[0].value, l[1].value) for l in sobre.iter_rows()])

    def test_texto_com_igual_nao_vira_formula(self):
        livro = self.abas(self.baixar(busca="=1+1"))
        celula = livro["Questionários"]["C2"]
        self.assertEqual((celula.value, celula.data_type), ("=1+1", "s"))
        busca = next(l[1] for l in livro["Sobre"].iter_rows() if l[0].value == "Busca")
        self.assertEqual((busca.value, busca.data_type), ("=1+1", "s"))  # o que a pessoa digitou também

    def test_cliente_so_exporta_o_que_ve(self):
        cli = self.pessoa("cliente", ["questionarios"], empresas=[self.a])
        self.assertEqual(self.codigos(self.baixar(cli)), ["100", "101"])
        self.assertEqual(self.baixar(cli, empresa="2").status_code, 404)

    def test_diretor_de_unidade_so_exporta_a_unidade_dele(self):
        cli = self.pessoa("diretor", ["questionarios"], unidades=[self.centro])
        self.assertEqual(self.codigos(self.baixar(cli)), ["100"])
        self.assertEqual(self.baixar(cli, empresa="1", unidade="11").status_code, 404)

    def test_sem_login_ou_sem_a_tela_nao_baixa(self):
        self.assertIn(self.baixar(APIClient()).status_code, (401, 403))
        cli = self.pessoa("outra", ["inicio", "epi"], empresas=[self.a])
        self.assertEqual(self.baixar(cli).status_code, 403)

    def test_parametros_invalidos(self):
        self.assertEqual(self.baixar(situacao="QUALQUER").status_code, 400)
        self.assertEqual(self.equipe.get(URL, {"inicio": "x", "fim": "y"}).status_code, 400)


class OpcaoVaziaEmPortuguesTests(TestCase):
    def test_admin_sem_texto_em_ingles(self):
        self.client.force_login(User.objects.create_superuser("adm", password="x"))
        for url in ("/admin/auth/user/", "/admin/core/modulo/add/", "/admin/auth/user/add/"):
            pagina = self.client.get(url)
            self.assertEqual(pagina.status_code, 200, url)
            self.assertNotIn("Select an option", pagina.content.decode(), url)
        self.assertIn("- Selecione uma opção -", self.client.get("/admin/auth/user/").content.decode())
