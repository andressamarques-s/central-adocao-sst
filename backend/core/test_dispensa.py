""""Não se aplica" por unidade: marcar em lote, desfazer e o efeito na previsão, na ficha e na importação."""
from io import StringIO

from django.core.management import call_command
from django.utils import timezone

from .adocao import hoje
from .models import DispensaTreinamento, Treinamento, TreinamentoImplantacao, Unidade
from .test_homologacao import API, Base

URL = API + "dispensas/"


class DispensaTests(Base):
    def setUp(self):
        super().setUp()
        Unidade.objects.create(empresa_codigo="1", codigo="11", nome="Escola Exemplo", nome_busca="ESCOLA EXEMPLO")
        self.outro = Treinamento.objects.exclude(pk=self.treinamento.pk).first()

    def marcar(self, **dados):
        corpo = {"empresa": "1", "unidades": ["10", "11"], "treinamentos": [self.treinamento.pk, self.outro.pk], **dados}
        return self.suporte.post(URL, corpo, format="json")

    def marcadas(self):
        return self.suporte.get(URL, {"empresa": "1"}).json()["dispensas"]

    def na_ficha(self):
        return [t["id"] for t in self.ficha()["treinamentos"]]

    def test_marca_varias_de_uma_vez_e_nao_repete(self):
        self.assertEqual(self.marcar().json(), {"salvas": 4, "ja_marcadas": 0, "ja_feitos": 0, "do_tipo": 0})
        self.assertEqual(self.marcar().json()["ja_marcadas"], 4)
        self.assertEqual(len(self.marcadas()), 4)
        self.assertEqual(self.marcadas()[0]["marcado_por"], "Marina")

    def test_pula_o_que_ja_foi_feito_no_ano(self):
        self.registrar(data=str(hoje()))
        resumo = self.marcar().json()
        self.assertEqual((resumo["salvas"], resumo["ja_feitos"]), (3, 1))

    def test_registrar_como_feito_desfaz_a_marca(self):
        self.marcar(unidades=["10"], treinamentos=[self.treinamento.pk])
        r = self.registrar(data=str(hoje()))
        self.assertTrue(r.json()["desfez_nao_se_aplica"])
        self.assertEqual(self.marcadas(), [])
        self.assertEqual(DispensaTreinamento.objects.get().cancelado_por.username, "marina")
        self.assertIn(self.treinamento.pk, self.na_ficha())
        self.assertFalse(self.registrar(data=str(hoje())).json()["desfez_nao_se_aplica"])

    def test_desfazer_guarda_quem_desfez_e_permite_marcar_de_novo(self):
        self.marcar()
        primeira = self.marcadas()[0]["id"]
        self.assertEqual(self.suporte.delete(URL + f"{primeira}/").status_code, 204)
        self.assertEqual(self.suporte.delete(URL + f"{primeira}/").status_code, 400)
        self.assertEqual(DispensaTreinamento.objects.get(pk=primeira).cancelado_por.username, "marina")
        self.assertEqual(self.marcar().json()["salvas"], 1)
        self.assertEqual((len(self.marcadas()), DispensaTreinamento.objects.count()), (4, 5))

    def test_tira_da_ficha_e_da_previsao_e_volta_ao_desfazer(self):
        self.suporte.post(API + "previsoes/", {"empresa": "1", "unidades": ["10"], "treinamentos": [self.treinamento.pk],
                                               "data": str(hoje()), "instrutor": "Marina"}, format="json")
        abertas = lambda: len(self.suporte.get(API + "previsoes/", {"empresa": "1"}).json()["previsoes"])
        self.marcar(unidades=["10"], treinamentos=[self.treinamento.pk])
        self.assertEqual((abertas(), self.treinamento.pk in self.na_ficha()), (0, False))
        self.suporte.delete(URL + f"{self.marcadas()[0]['id']}/")
        self.assertEqual((abertas(), self.treinamento.pk in self.na_ficha()), (1, True))

    def test_a_importacao_da_planilha_nao_traz_de_volta_o_que_foi_desfeito(self):
        TreinamentoImplantacao.objects.create(ano=hoje().year, cnpj="11111111000111", instituicao="Sede Exemplo",
                                              modulo="exames", situacao_planilha="NÃO SE APLICA", lido_em=timezone.now())
        call_command("importar_treinamentos_planilha", stdout=StringIO())
        self.suporte.delete(URL + f"{self.marcadas()[0]['id']}/")
        call_command("importar_treinamentos_planilha", stdout=StringIO())
        self.assertEqual((self.marcadas(), DispensaTreinamento.objects.count()), ([], 1))

    def test_recusa_dados_errados(self):
        for erro in ({"empresa": "9"}, {"unidades": []}, {"treinamentos": []}):
            self.assertEqual(self.marcar(**erro).status_code, 400, erro)
        self.assertFalse(DispensaTreinamento.objects.exists())
