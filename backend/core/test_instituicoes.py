"""
Lista de instituições acompanhadas (dados inventados): importação, contagem do painel, classificação e aviso no sino.
"""
from datetime import date
from io import BytesIO
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client
from openpyxl import load_workbook

from .instituicoes import A_CLASSIFICAR, a_classificar, do_soc, importar, ligar
from .models import (Carteira, Empresa, Instituicao, Modulo, RegistroTreinamento, Treinamento, Unidade, UnidadeClassificada)
from .test_homologacao import Base, cliente, pessoa

URL = "/api/homologacao/painel/"
PLANILHA = "União,Campo,Nome,Unidade,CNPJ\n"


def unidade(codigo, nome, cnpj="", empresa="1"):
    return Unidade.objects.create(empresa_codigo=empresa, codigo=codigo, nome=nome, nome_busca=nome.upper(), cnpj=cnpj)


def planilha(*linhas):
    return (PLANILHA + "".join(f"X,{campo},{nome},{nome},{cnpj}\n" for campo, nome, cnpj in linhas)).encode("utf-8-sig")


@patch("core.views_painel.hoje", return_value=date(2027, 8, 1))
class ListaTests(Base):
    def setUp(self):
        super().setUp()
        Treinamento.objects.exclude(modulo="exames").update(ativo=False)
        self.exames = Treinamento.objects.get(modulo="exames")
        Unidade.objects.filter(pk=self.unidade.pk).update(cnpj="11111111000111")

    def painel(self, cli=None):
        return (cli or self.suporte).get(URL, {"ano": 2027}).json()["unidades"]

    def nomes(self, cli=None):
        return sorted(u["nome"] for u in self.painel(cli))

    def feito(self, unidade_codigo, empresa="1"):
        RegistroTreinamento.objects.create(empresa_codigo=empresa, unidade_codigo=unidade_codigo, treinamento=self.exames,
                                           data=date(2027, 3, 1), instrutor="Marina")

    def test_sem_lista_conta_tudo_e_nada_fica_para_classificar(self, _):
        unidade("11", "Outra")
        self.assertEqual(self.nomes(), ["Outra", "Sede Exemplo"])
        self.assertEqual(a_classificar(), [])

    def test_so_conta_o_que_esta_na_lista(self, _):
        unidade("11", "Fora da lista", "22222222000122")
        importar(planilha(("AX1", "Sede", "11.111.111/0001-11"), ("AX1", "Sem cadastro", "33333333000133")))
        self.assertEqual(self.nomes(), ["Sede Exemplo"])
        self.assertEqual([u.nome for u, _e in a_classificar()], ["Fora da lista"])

    def test_cnpjs_da_mesma_instituicao_contam_juntos(self, _):
        unidade("11", "Outra unidade", "22222222000122")
        unidade("12", "Mesmo CNPJ", "11111111000111")
        importar(planilha(("AX1", "Instituição Junta", "11111111000111"), ("AX1", "Instituição Junta", "22222222000122")))
        self.feito("11")
        linhas = self.painel()
        self.assertEqual([(u["nome"], u["codigo"]) for u in linhas], [("Instituição Junta", "")])
        self.assertEqual([i["situacao"] for i in linhas[0]["itens"]], ["realizado"])  # feito numa vale para todas

    def test_quem_so_tem_uma_unidade_da_instituicao_na_carteira_ve_o_total_dela(self, _):
        unidade("11", "Outra unidade", "11111111000111")
        importar(planilha(("AX1", "Instituição Junta", "11111111000111")))
        self.feito("11")
        carteira = Carteira.objects.create(nome="Dupla")
        carteira.usuarios.add(pessoa("bruno"))
        carteira.unidades.add(self.unidade)
        cli = cliente(carteira.usuarios.get())
        cli.cookies["carteira"] = "1"
        self.assertEqual([i["situacao"] for u in self.painel(cli) for i in u["itens"]], ["realizado"])
        # Quem não tem nenhuma unidade da instituição não a vê
        alheia = unidade("12", "Alheia", "55555555000155")
        importar(planilha(("AX1", "Alheia", "55555555000155")))
        carteira.unidades.set([alheia])
        self.assertEqual(self.nomes(cli), ["Alheia"])

    def test_igrejas_ligam_pela_associacao(self, _):
        Empresa.objects.create(codigo="2", nome="AX1/IGRE - ASSOCIAÇÃO EXEMPLO - 2")
        unidade("20", "Igreja A", "44444444000101", "2")
        unidade("21", "Igreja B", "44444444000102", "2")
        importar(planilha(("AX1", "AX1/IGREJAS - ASSOCIAÇÃO EXEMPLO", "44444444000999")))
        self.feito("21", "2")
        linhas = self.painel()
        self.assertEqual([(u["nome"], [i["situacao"] for i in u["itens"]]) for u in linhas], [("Igrejas", ["realizado"])])

    def test_classificar_a_mao_vale_antes_do_cnpj(self, _):
        outra = unidade("11", "Sem CNPJ")
        importar(planilha(("AX1", "Sede", "11111111000111")))
        sede = Instituicao.objects.get()
        UnidadeClassificada.objects.create(empresa_codigo="1", unidade_codigo=outra.codigo, instituicao=sede)
        self.assertEqual(self.nomes(), ["Sede"])  # as duas numa linha, com o nome da lista
        UnidadeClassificada.objects.all().update(instituicao=None)
        self.assertEqual(self.nomes(), ["Sede Exemplo"])
        self.assertEqual(a_classificar(), [])
        UnidadeClassificada.objects.all().delete()
        self.assertEqual(ligar(*do_soc())[("1", "11")], A_CLASSIFICAR)

    def test_instituicao_fora_da_contagem(self, _):
        importar(planilha(("AX1", "Sede", "11111111000111")))
        Instituicao.objects.update(acompanhar=False)
        self.assertEqual(self.painel(), [])
        self.assertEqual(a_classificar(), [])

    def test_a_planilha_de_conferencia_mostra_onde_cada_unidade_ficou(self, _):
        unidade("11", "Fora da lista")
        importar(planilha(("AX1", "Sede", "11111111000111")))
        livro = load_workbook(BytesIO(self.suporte.get("/api/homologacao/painel/unidades/").content))
        self.assertEqual(livro["Resumo"]["A2"].value, "Pela lista de instituições (como o painel conta)")
        self.assertEqual(livro["Resumo"]["B2"].value, 1)
        linhas = list(livro["Empresas e unidades"].iter_rows(values_only=True))
        self.assertEqual({l[6]: l[-1] for l in linhas[1:]}, {"Sede Exemplo": "Sede", "Fora da lista": "A classificar"})

    def test_o_sino_avisa_so_quem_classifica(self, _):
        unidade("11", "Fora da lista")
        importar(planilha(("AX1", "Sede", "11111111000111")))

        def avisos(cli):
            return [i["titulo"] for i in cli.get("/api/notificacoes/").json()["itens"] if i["chave"].startswith("classificar:")]

        chefe = User.objects.create_superuser("chefe", password="x")
        self.assertEqual(avisos(cliente(chefe)), ["1 unidade para classificar"])
        self.assertEqual(avisos(self.suporte), [])


class ImportacaoTests(Base):
    def test_junta_por_nome_so_acrescenta_e_avisa(self):
        primeiro = importar(planilha(("ax1", "Escola", "11.111.111/0001-11"), ("AX1", "ESCOLA", "22222222000122"),
                                     ("AX1", "Outra", "11111111000111"), ("AX1", "Curta", "123"), ("AX1", "", "")))
        self.assertEqual((primeiro["novas"], primeiro["cnpjs"], len(primeiro["problemas"])), (3, 2, 2))
        escola = Instituicao.objects.get(nome="Escola")
        self.assertEqual((escola.associacao, escola.lista_de_cnpjs()), ("AX1", ["11111111000111", "22222222000122"]))
        Instituicao.objects.filter(pk=escola.pk).update(acompanhar=False)
        segundo = importar(planilha(("AX1", "Escola", "11111111000111")))
        self.assertEqual((segundo["novas"], segundo["cnpjs"]), (0, 0))
        escola.refresh_from_db()
        self.assertEqual((escola.acompanhar, len(escola.lista_de_cnpjs())), (False, 2))

    def test_aceita_ponto_e_virgula_do_excel(self):
        conteudo = "Campo;Nome;CNPJ\nAX1;Colégio;11111111000111\n".encode("cp1252")
        self.assertEqual(importar(conteudo)["novas"], 1)
        self.assertEqual(Instituicao.objects.get().nome, "Colégio")


class AdministracaoTests(Base):
    def setUp(self):
        super().setUp()
        self.admin = Client()
        self.admin.force_login(User.objects.create_superuser("chefe", password="x"))

    def enviar(self, conteudo, cli=None):
        return (cli or self.admin).post("/admin/core/instituicao/importar/",
                                        {"planilha": SimpleUploadedFile("lista.csv", conteudo)}, follow=True)

    def test_importar_listar_e_classificar(self):
        resposta = self.enviar(planilha(("AX1", "Instituição Modelo", "99999999000199")))
        self.assertContains(resposta, "Importado: 1 instituições novas e 1 CNPJs incluídos.")
        self.assertContains(resposta, "sem cadastro no SOC")
        self.assertContains(resposta, "Classificar unidades (1)")
        self.assertContains(self.admin.get("/admin/core/instituicao/classificar/"), "Sede Exemplo")
        resposta = self.admin.post("/admin/core/instituicao/classificar/", {"u:1:10": "nova"}, follow=True)
        self.assertContains(resposta, "Nenhuma unidade para classificar.")
        self.assertEqual(Instituicao.objects.get(nome="Sede Exemplo").classificadas.count(), 1)
        tela = self.admin.get("/admin/core/instituicao/classificar/")
        self.assertContains(tela, "Já decididas")
        self.assertContains(tela, "Desfazer")
        escolha = UnidadeClassificada.objects.get()
        resposta = self.admin.post("/admin/core/instituicao/classificar/", {"desfazer": str(escolha.pk)}, follow=True)
        self.assertContains(resposta, "Desfeito.")
        self.assertEqual(UnidadeClassificada.objects.count(), 0)
        self.assertContains(self.admin.get("/admin/"), "Instituições acompanhadas")

    def test_escolha_vazia_ou_estranha_nao_grava(self):
        self.enviar(planilha(("AX1", "Instituição Modelo", "99999999000199")))
        for escolha in ("", "xyz", "123456"):
            self.admin.post("/admin/core/instituicao/classificar/", {"u:1:10": escolha})
        self.assertEqual(UnidadeClassificada.objects.count(), 0)

    def test_planilha_sem_as_colunas(self):
        self.assertContains(self.enviar(b"a,b\n1,2\n"), "precisa ter as colunas")
        self.assertEqual(Instituicao.objects.count(), 0)

    def test_so_quem_administra(self):
        equipe = Client()
        equipe.force_login(User.objects.create_user("comum", password="x", is_staff=True))
        self.assertEqual(self.enviar(planilha(("AX1", "Y", "")), equipe).status_code, 403)
        self.assertEqual(equipe.get("/admin/core/instituicao/classificar/").status_code, 403)

    def test_formulario_recusa_cnpj_repetido_e_incompleto(self):
        self.enviar(planilha(("AX1", "Primeira", "99999999000199")))
        base = {"nome": "Segunda", "associacao": "ax1", "acompanhar": "on"}
        for cnpjs, erro in (("99999999000199", "já está em"), ("123", "CNPJ incompleto")):
            self.assertContains(self.admin.post("/admin/core/instituicao/add/", {**base, "cnpjs": cnpjs}), erro)
        self.assertContains(self.admin.post("/admin/core/instituicao/add/", {**base, "nome": "primeira"}), "Já existe")
        self.admin.post("/admin/core/instituicao/add/", {**base, "cnpjs": "88.888.888/0001-88\n"})
        self.assertEqual(Instituicao.objects.get(nome="Segunda").cnpjs, "88888888000188")


class OrganizacaoDaAdministracaoTests(Base):
    def setUp(self):
        super().setUp()
        self.admin = Client()
        self.admin.force_login(User.objects.create_superuser("chefe", password="x"))

    def test_frase_no_topo_das_listas(self):
        for modelo, trecho in (("core/unidade", "ajusta só a união"), ("core/instituicao", "quem conta no painel"),
                               ("auth/user", "Quem entra no sistema"), ("core/modulo", "A ligação com o SOC")):
            self.assertContains(self.admin.get(f"/admin/{modelo}/"), trecho)
        self.assertNotContains(self.admin.get("/admin/core/modulo/add/"), "A ligação com o SOC")

    def test_o_que_vem_do_soc_nao_se_cria_nem_se_apaga(self):
        for modelo in ("empresa", "unidade", "usuariosoc"):
            self.assertEqual(self.admin.get(f"/admin/core/{modelo}/add/").status_code, 403, modelo)
        self.assertEqual(self.admin.post(f"/admin/core/unidade/{self.unidade.pk}/delete/", {"post": "yes"}).status_code, 403)
        self.assertTrue(Unidade.objects.filter(pk=self.unidade.pk).exists())

    def test_historico_nao_se_apaga(self):
        from django.contrib import admin as django_admin
        from django.test import RequestFactory
        pedido = RequestFactory().get("/admin/")
        pedido.user = User.objects.get(username="chefe")
        protegidos = {m.__name__ for m, a in django_admin.site._registry.items() if not a.has_delete_permission(pedido)}
        self.assertLessEqual({"Foto", "ExecucaoSincronizacao", "EnvioConciliacao", "EnvioConvocacao", "EnvioPresenca",
                              "Empresa", "Unidade", "UsuarioSoc"}, protegidos)
        self.assertNotIn("AccessAttempt", protegidos)  # excluir é o desbloqueio

    def test_itens_que_sairam_do_menu(self):
        pagina = self.admin.get("/admin/")
        self.assertNotContains(pagina, "Registros exportados")
        self.assertNotContains(pagina, "Unidades classificadas")
        self.assertNotContains(pagina, "Grupos")

    def test_a_chave_do_soc_nao_aparece_e_em_branco_mantem(self):
        modulo = Modulo.objects.create(nome="Teste", codigo="999", chave="chave-inventada-123", tipo_saida="json")
        url = f"/admin/core/modulo/{modulo.pk}/change/"
        self.assertNotContains(self.admin.get(url), "chave-inventada-123")
        dados = {"nome": "Teste 2", "codigo": "999", "chave": "", "tipo_saida": "json", "ativo": "on",
                 "campo_filtro_empresa": modulo.campo_filtro_empresa, "campo_data_inicio": "", "campo_data_fim": "",
                 "parametros_fixos": "{}"}
        resposta = self.admin.post(url, dados)
        self.assertEqual(resposta.status_code, 302, resposta.content[:0])
        modulo.refresh_from_db()
        self.assertEqual((modulo.nome, modulo.chave), ("Teste 2", "chave-inventada-123"))
        self.admin.post(url, {**dados, "chave": "outra-inventada"})
        modulo.refresh_from_db()
        self.assertEqual(modulo.chave, "outra-inventada")
