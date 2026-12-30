"""Minha carteira: com o filtro ligado, as telas mostram só as empresas e unidades da carteira."""
from datetime import timedelta

from django.contrib.auth.models import User
from django.test import RequestFactory, TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from core.adocao import hoje
from core.carteira import FiltroDaCarteira, locais_do_usuario
from core.models import (AtendimentoInCompany, Carteira, ChamadoSuporte, ConvocacaoExame, Empresa, Funcao, PerfilAcesso,
                         Pessoa, RegistroTreinamento, Treinamento, Unidade, UsuarioSoc, UsuarioSocEmpresa, Vinculo)
from core.acesso import CHAVES as _TELAS, SOB_LIBERACAO as _SOB

TELAS_ANTIGAS = [t for t in _TELAS if t not in _SOB]  # o que um cadastro antigo via

# Na carteira: a Alfa inteira e só a unidade "Beta Sede". Fora: "Beta Escondida" e a empresa Gama.
DE_FORA = ("Escondida", "Gama")


class Base(TestCase):
    def setUp(self):
        for codigo, nome in [("1", "Alfa"), ("2", "Beta"), ("3", "Gama")]:
            Empresa.objects.create(codigo=codigo, nome=nome)
        agora, funcao = timezone.now(), Funcao.objects.create(nome="Direção", nome_busca="DIRECAO")
        self.unidades = {}
        for empresa, codigo, nome in [("1", "10", "Alfa Sede"), ("2", "20", "Beta Sede"), ("2", "21", "Beta Escondida"),
                                      ("3", "30", "Gama Sede")]:
            unidade = Unidade.objects.create(empresa_codigo=empresa, codigo=codigo, nome=nome, nome_busca=nome.upper())
            self.unidades[codigo] = unidade
            pessoa = Pessoa.objects.create(nome=f"Contato {nome}", nome_busca=f"CONTATO {nome.upper()}", email=f"{codigo}@exemplo.org")
            Vinculo.objects.create(pessoa=pessoa, unidade=unidade, funcao=funcao)
            ConvocacaoExame.objects.create(
                empresa_codigo=empresa, funcionario_codigo=codigo, codigo_exame="CLINICO", nome_exame="Exame clínico",
                nome_funcionario=f"Pessoa {nome}", unidade_nome=nome, unidade_codigo=codigo, situacao_funcionario="Ativo",
                refazer=hoje() - timedelta(days=3), visto_desde=agora, visto_ate=agora)
            AtendimentoInCompany.objects.create(empresa_codigo=empresa, unidade_codigo=codigo, unidade_nome=nome, data=hoje(),
                                                prestador_nome="Clínica")
            RegistroTreinamento.objects.create(empresa_codigo=empresa, unidade_codigo=codigo, data=hoje(), instrutor="X",
                                               treinamento=Treinamento.objects.first(), participantes=["P"])
        for linha, nome in enumerate(["Alfa", "Gama"], 1):
            ChamadoSuporte.objects.create(ano=2026, linha=linha, instituicao=nome, data_inicial=hoje(), lido_em=agora)
        for codigo, nome in [("1", "Alfa"), ("3", "Gama")]:
            login = UsuarioSoc.objects.create(codigo=codigo, login=f"login.{nome}", empresas_lidas=True, lido_em=agora)
            UsuarioSocEmpresa.objects.create(usuario=login, empresa_codigo=codigo, empresa_nome=nome)

        self.usuario = User.objects.create_superuser("chefe", password="x")
        self.carteira = Carteira.objects.create(nome="Dupla 1")
        self.carteira.usuarios.add(self.usuario)
        self.carteira.empresas.add(Empresa.objects.get(codigo="1"))
        self.carteira.unidades.add(self.unidades["20"])

    def cliente(self, usuario=None, ligada=True):
        cli = APIClient()
        cli.force_login(User.objects.get(pk=(usuario or self.usuario).pk))
        if ligada:
            cli.cookies["carteira"] = "1"
        return cli


def rotas():
    periodo = f"inicio={hoje() - timedelta(days=90)}&fim={hoje()}"
    return [f"empresas/", f"inicio/", f"adocao/?{periodo}", f"adocao/2/unidades/?{periodo}", "convocacao/", "convocacao/2/",
            "envio-convocacao/?empresa=2", f"exames/?{periodo}", f"epi/?{periodo}&empresa=", f"atestados/?{periodo}",
            f"treinamentos/?{periodo}", f"questionarios/?{periodo}", f"vidas/?{periodo}", "implantacao/",
            f"suporte/chamados/?{periodo}", "usuarios-soc/", "contatos/", "contatos/opcoes/",
            f"in-company/?inicio={hoje() - timedelta(days=90)}&fim={hoje()}", "in-company/atendimentos/",
            "in-company/unidades/?empresa=2", "homologacao/opcoes/", "homologacao/unidades/?empresa=2",
            "homologacao/treinamentos/", "homologacao/registrar/"]


class FiltroTests(Base):
    def test_ligada_nenhuma_tela_mostra_o_que_esta_fora(self):
        cli = self.cliente()
        for rota in rotas():
            resposta = cli.get("/api/" + rota)
            self.assertEqual(resposta.status_code, 200, rota)
            corpo = resposta.content.decode()
            for nome in DE_FORA:
                self.assertNotIn(nome, corpo, rota)

    def test_desligada_tudo_continua_como_antes(self):
        cli = self.cliente(ligada=False)
        self.assertEqual([e["codigo"] for e in cli.get("/api/empresas/").json()["empresas"]], ["1", "2", "3"])
        self.assertIn("Beta Escondida", cli.get("/api/homologacao/treinamentos/").content.decode())

    def test_o_que_esta_na_carteira_continua_aparecendo(self):
        cli = self.cliente()
        empresas = cli.get("/api/empresas/").json()["empresas"]
        self.assertEqual([(e["nome"], e["acesso"]) for e in empresas], [("Alfa", "inteira"), ("Beta", "unidades")])
        for rota, esperados in [("convocacao/", ("Pessoa Alfa Sede", "Pessoa Beta Sede")),
                                ("homologacao/treinamentos/", ("Alfa Sede", "Beta Sede")),
                                ("contatos/", ("Contato Alfa Sede", "Contato Beta Sede")),
                                ("in-company/atendimentos/", ("Alfa Sede", "Beta Sede")),
                                ("usuarios-soc/", ("login.Alfa",))]:
            corpo = cli.get("/api/" + rota).content.decode()
            for nome in esperados:
                self.assertIn(nome, corpo, rota)
        self.assertEqual(cli.get("/api/inicio/").json()["empresas"], 2)

    def test_local_fora_da_carteira_nao_abre(self):
        cli = self.cliente()
        for rota in ("convocacao/3/", "adocao/3/", "adocao/2/", "adocao/2/unidades/21/", "vidas/?empresa=3"):
            self.assertEqual(cli.get("/api/" + rota).status_code, 404, rota)

    def test_nunca_libera_o_que_o_perfil_nao_libera(self):
        cliente = User.objects.create_user("cliente", password="x")
        perfil = PerfilAcesso.objects.create(usuario=cliente, telas=TELAS_ANTIGAS)
        perfil.unidades.add(self.unidades["21"])
        self.carteira.usuarios.add(cliente)  # a carteira tem a Alfa e a unidade 20, que o cliente não vê
        self.assertEqual(self.cliente(cliente).get("/api/empresas/").json()["empresas"], [])

    def test_quem_nao_tem_carteira_nao_e_afetado_pelo_cookie(self):
        outra = User.objects.create_superuser("outra", password="x")
        self.assertEqual(len(self.cliente(outra).get("/api/empresas/").json()["empresas"]), 3)
        self.assertEqual(self.cliente(outra).get("/api/sessao/").json()["carteiras"], [])

    def test_sessao_informa_as_carteiras_sem_mudar_o_tipo_de_acesso(self):
        dados = self.cliente().get("/api/sessao/").json()
        self.assertEqual((dados["carteiras"], dados["so_unidades"]), (["Dupla 1"], False))
        self.assertEqual(dados["carteira_unidades"], 2)  # a unidade da Alfa (inteira) e a escolhida da Beta

    def test_duas_carteiras_somam_e_empresa_inteira_prevalece(self):
        outra = Carteira.objects.create(nome="Dupla 2")
        outra.usuarios.add(self.usuario)
        outra.empresas.add(Empresa.objects.get(codigo="2"))
        outra.unidades.add(self.unidades["30"])
        self.assertEqual(locais_do_usuario(self.usuario), {"1": None, "2": None, "3": {"30"}})

    def test_conciliacao_de_vidas_ignora_a_carteira(self):
        marcados = []
        filtro = FiltroDaCarteira(lambda pedido: marcados.append(getattr(pedido.user, "carteira_ligada", False)))
        for caminho in ("/api/vidas/", "/api/vidas/conciliacao/", "/api/vidas/competencia/", "/admin/"):
            pedido = RequestFactory().get(caminho)
            pedido.COOKIES["carteira"], pedido.user = "1", User.objects.get(pk=self.usuario.pk)
            filtro(pedido)
        self.assertEqual(marcados, [True, False, False, False])
