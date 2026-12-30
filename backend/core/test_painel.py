"""Números do painel de treinamentos: a regra de 2027 em diante, 2026 da planilha e quem pode ver."""
from datetime import date
from io import BytesIO
from unittest.mock import patch

from django.utils import timezone
from openpyxl import load_workbook

from .models import (CampoInstitucional, Carteira, DispensaTreinamento, Empresa, PrevisaoTreinamento, RegistroTreinamento,
                     Treinamento, TreinamentoImplantacao, Uniao, Unidade)
from .test_homologacao import API, Base, cliente, pessoa
from .views_painel import _de_igrejas, uf_de

URL = API + "painel/"


@patch("core.views_painel.hoje", return_value=date(2027, 8, 1))
class PainelTests(Base):
    def setUp(self):
        super().setUp()
        Unidade.objects.filter(pk=self.unidade.pk).update(uf="PR", cidade="Cidade Exemplo")
        Treinamento.objects.exclude(modulo__in=["exames", "epi", "carga"]).update(ativo=False)
        self.epi = Treinamento.objects.get(modulo="epi")
        self.carga = Treinamento.objects.get(modulo="carga")
        Treinamento.objects.filter(pk=self.carga.pk).update(sede=Treinamento.OPCIONAL)

    def painel(self, cli=None, **pedido):
        return (cli or self.suporte).get(URL, pedido).json()

    def itens(self, **pedido):
        return {i["t"]: i for u in self.painel(**pedido)["unidades"] for i in u["itens"]}

    def marca(self, modelo, **campos):
        return modelo.objects.create(empresa_codigo="1", unidade_codigo="10", **campos)

    def test_o_opcional_so_conta_com_previsao_ou_registro(self, _):
        self.assertEqual(set(self.itens(ano=2027)), {str(self.treinamento.pk), str(self.epi.pk)})
        self.marca(PrevisaoTreinamento, treinamento=self.carga, data=date(2027, 9, 1), instrutor="Marina")
        self.assertEqual(self.itens(ano=2027)[str(self.carga.pk)]["situacao"], "pendente")

    def test_realizado_atrasado_e_nao_se_aplica(self, _):
        self.marca(RegistroTreinamento, treinamento=self.treinamento, data=date(2027, 3, 5), instrutor="Marina")
        self.marca(PrevisaoTreinamento, treinamento=self.epi, data=date(2027, 7, 31), instrutor="Caio")
        itens = self.itens(ano=2027)
        feito, atrasado = itens[str(self.treinamento.pk)], itens[str(self.epi.pk)]
        self.assertEqual((feito["situacao"], feito["realizada"], feito["quem"]), ("realizado", "2027-03-05", "Marina"))
        self.assertEqual((atrasado["situacao"], atrasado["prevista"], atrasado["quem"]), ("atrasado", "2027-07-31", "Caio"))
        self.marca(DispensaTreinamento, treinamento=self.epi)
        self.assertNotIn(str(self.epi.pk), self.itens(ano=2027))
        self.assertEqual(self.painel(ano=2027)["unidades"][0]["fora"], [str(self.epi.pk)])

    def test_o_ano_recomeca(self, _):
        self.marca(RegistroTreinamento, treinamento=self.treinamento, data=date(2026, 3, 5), instrutor="Marina")
        self.assertEqual(self.itens(ano=2027)[str(self.treinamento.pk)]["situacao"], "pendente")

    def test_fica_de_fora_unidade_inativa_e_empresa_de_teste(self, _):
        Unidade.objects.create(empresa_codigo="1", codigo="11", nome="Fechada", nome_busca="FECHADA", ativa=False)
        Empresa.objects.create(codigo="2", nome="Base de Teste", fora_das_telas_gerais=True)
        Unidade.objects.create(empresa_codigo="2", codigo="20", nome="Teste", nome_busca="TESTE")
        self.assertEqual([u["nome"] for u in self.painel(ano=2027)["unidades"]], ["Sede Exemplo"])

    def test_responsaveis_sao_as_pessoas_da_carteira(self, _):
        dupla = Carteira.objects.create(nome="Dupla")
        dupla.usuarios.add(pessoa("bruno"), pessoa("alice"))
        dupla.empresas.add(self.empresa)
        unidade = self.painel(ano=2027)["unidades"][0]
        self.assertEqual((unidade["responsaveis"], unidade["uf"], unidade["cidade"]), (["Alice", "Bruno"], "PR", "Cidade Exemplo"))
        Empresa.objects.filter(pk=self.empresa.pk).update(nome="AX1/EDUC - ASSOCIAÇÃO EXEMPLO - 1")
        self.assertEqual(self.painel(ano=2027)["unidades"][0]["associacao"], "AX1")

    def test_minha_carteira_filtra(self, _):
        Unidade.objects.create(empresa_codigo="1", codigo="11", nome="Escola", nome_busca="ESCOLA")
        carteira = Carteira.objects.create(nome="Dupla")
        carteira.usuarios.add(pessoa("bruno"))
        carteira.unidades.add(self.unidade)
        cli = cliente(carteira.usuarios.get())
        self.assertEqual(len(self.painel(cli, ano=2027)["unidades"]), 2)
        cli.cookies["carteira"] = "1"
        self.assertEqual([u["nome"] for u in self.painel(cli, ano=2027)["unidades"]], ["Sede Exemplo"])

    def test_2026_vem_da_planilha_mesmo_com_aba_de_2027(self, _):
        linha = dict(cnpj="11111111000111", instituicao="Sede Exemplo", modulo="exames", estado="Paraná", cidade="Cidade Exemplo",
                     uniao="UX1", responsavel_unidade="Marina", lido_em=timezone.now())
        TreinamentoImplantacao.objects.create(ano=2026, data_realizacao=date(2026, 5, 4), responsavel_realizacao="Caio", **linha)
        TreinamentoImplantacao.objects.create(ano=2027, **linha)
        painel = self.painel(ano=2026)
        unidade = painel["unidades"][0]
        self.assertTrue(painel["da_planilha"])
        self.assertEqual((unidade["instituicao"], unidade["uniao"], unidade["uf"], unidade["responsaveis"]),
                         ("Associação Exemplo", "UX1", "PR", ["Marina"]))
        self.assertEqual((unidade["itens"][0]["situacao"], unidade["itens"][0]["realizada"]), ("realizado", "2026-05-04"))

    def test_2026_nao_soma_o_que_foi_feito_em_outros_anos(self, _):
        linha = dict(cnpj="11111111000111", instituicao="Sede Exemplo", modulo="exames", lido_em=timezone.now())
        TreinamentoImplantacao.objects.create(ano=2025, data_realizacao=date(2025, 5, 4), **linha)
        TreinamentoImplantacao.objects.create(ano=2026, **linha)
        Unidade.objects.filter(pk=self.unidade.pk).update(cnpj=linha["cnpj"])
        exames = Treinamento.objects.get(modulo="exames")
        self.marca(RegistroTreinamento, treinamento=exames, data=date(2027, 3, 5), instrutor="Marina")
        item = self.painel(ano=2026)["unidades"][0]["itens"][0]
        self.assertEqual((item["situacao"], item["realizada"]), ("pendente", None))
        self.marca(RegistroTreinamento, treinamento=exames, data=date(2026, 6, 1), instrutor="Caio")
        item = self.painel(ano=2026)["unidades"][0]["itens"][0]
        self.assertEqual((item["situacao"], item["realizada"], item["quem"]), ("realizado", "2026-06-01", "Caio"))

    def test_o_ano_padrao_e_o_atual(self, _):
        self.assertEqual((self.painel()["ano"], self.painel(ano="abc")["ano"], self.painel()["anos"]), (2027, 2027, [2026, 2027]))

    def test_so_a_equipe_com_a_tela(self, _):
        sem_tela = cliente(pessoa("sem", permissoes={}))
        de_fora = cliente(pessoa("fora", todas_empresas=False))
        self.assertEqual((sem_tela.get(URL).status_code, de_fora.get(URL).status_code), (403, 403))

    def test_estado_por_extenso_vira_sigla(self, _):
        self.assertEqual((uf_de("Paraná"), uf_de("sp"), uf_de("  mato grosso do sul "), uf_de("??")), ("PR", "SP", "MS", ""))

    def test_a_lista_em_excel_compara_por_unidade_e_por_cnpj(self, _):
        Unidade.objects.filter(pk=self.unidade.pk).update(cnpj="11.111.111/0001-11")
        Unidade.objects.create(empresa_codigo="1", codigo="11", nome="=1+1", nome_busca="X", cnpj="11111111000111")
        resposta = self.suporte.get(URL + "unidades/")
        self.assertEqual(resposta.status_code, 200)
        livro = load_workbook(BytesIO(resposta.content))
        resumo = [linha[1:] for linha in livro["Resumo"].iter_rows(min_row=2, values_only=True)]
        self.assertEqual(resumo, [(2, 4), (2, 4), (1, 2), (1, 2)])
        lista = livro["Empresas e unidades"]
        self.assertEqual(lista.max_row, 3)
        self.assertEqual({(c.value, c.data_type) for c in lista["G"][1:]}, {("=1+1", "s"), ("Sede Exemplo", "s")})

    def test_sem_exportar_nao_baixa_a_lista(self, _):
        so_consulta = cliente(pessoa("olha", permissoes={"consulta_treinamentos": ["consulta"]}))
        self.assertEqual(so_consulta.get(URL + "unidades/").status_code, 403)

    def test_a_uniao_vem_da_unidade_depois_do_campo_depois_da_empresa(self, _):
        Empresa.objects.filter(pk=self.empresa.pk).update(nome="AX1/EDUC - Exemplo")
        nomes = ("da unidade", "do campo", "da empresa")
        unidade, campo, empresa = [Uniao.objects.create(nome=n, nome_busca=n) for n in nomes]
        uniao = lambda: self.painel(ano=2027)["unidades"][0]["uniao"]
        self.assertEqual(uniao(), "")
        Empresa.objects.filter(pk=self.empresa.pk).update(uniao=empresa)
        self.assertEqual(uniao(), "da empresa")
        CampoInstitucional.objects.create(sigla="AX1", uniao=campo)
        self.assertEqual(uniao(), "do campo")
        Unidade.objects.filter(pk=self.unidade.pk).update(uniao=unidade)
        self.assertEqual(uniao(), "da unidade")

    def test_as_igrejas_contam_juntas_e_o_feito_em_uma_vale_para_o_grupo(self, _):
        Empresa.objects.filter(pk=self.empresa.pk).update(nome="AX1 - ASSOCIAÇÃO EXEMPLO DA ORX - IGREJAS")
        Unidade.objects.create(empresa_codigo="1", codigo="11", nome="Igreja B", ativa=True, uf="PR", cidade="Londrina")
        linhas = self.painel(ano=2027)["unidades"]
        self.assertEqual([(u["nome"], u["cidade"], len(u["itens"])) for u in linhas], [("Igrejas", "", 2)])
        RegistroTreinamento.objects.create(empresa_codigo="1", unidade_codigo="11", treinamento=self.treinamento,
                                           data=date(2027, 3, 5), instrutor="Marina")
        self.marca(DispensaTreinamento, treinamento=self.epi)  # só numa: o grupo continua esperando
        itens = self.itens(ano=2027)
        self.assertEqual((itens[str(self.treinamento.pk)]["situacao"], itens[str(self.epi.pk)]["situacao"]),
                         ("realizado", "pendente"))
        DispensaTreinamento.objects.create(empresa_codigo="1", unidade_codigo="11", treinamento=self.epi)
        linha = self.painel(ano=2027)["unidades"][0]
        self.assertEqual(([i["t"] for i in linha["itens"]], linha["fora"]),
                         ([str(self.treinamento.pk)], [str(self.epi.pk)]))

    def test_reconhece_a_empresa_de_igrejas_pelo_nome_do_soc(self, _):
        for nome in ("AX1 - ASSOCIAÇÃO EXEMPLO DA ORX - IGREJAS", "AX5 - ASSOCIAÇÃO EXEMPLO - IGREJA",
                     "AY1 - Associação Exemplo - Igrejas", "MX1 - Sede - Igrejas", "ABC/IGRE - ASSOCIAÇÃO EXEMPLO - 142",
                     "ABC/IGREJAS - EXEMPLO", "AY5 - IGRE"):
            self.assertTrue(_de_igrejas(nome), nome)
        for nome in ("UX4 - UNIAO DA IGREJA EXEMPLO DO SETIMO DIA", "AX1 - IGREJA EXEMPLO CENTRAL", "AX1/EDUC - EXEMPLO",
                     "AY2 - DA IGREJA EXEMPLO - SEDE"):
            self.assertFalse(_de_igrejas(nome), nome)
