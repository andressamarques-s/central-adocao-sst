"""Previsão de treinamento: marcar em lote, trocar a data, sair da lista e excluir."""
from datetime import timedelta

from .adocao import hoje
from .models import DispensaTreinamento, PrevisaoTreinamento, Treinamento, Unidade
from .test_homologacao import API, Base

URL = API + "previsoes/"


class PrevisaoTests(Base):
    def setUp(self):
        super().setUp()
        Unidade.objects.create(empresa_codigo="1", codigo="11", nome="Escola Exemplo", nome_busca="ESCOLA EXEMPLO")
        self.outro = Treinamento.objects.exclude(pk=self.treinamento.pk).first()
        self.data = hoje() + timedelta(days=10) if (hoje() + timedelta(days=10)).year == hoje().year else hoje()

    def marcar(self, **dados):
        corpo = {"empresa": "1", "unidades": ["10", "11"], "treinamentos": [self.treinamento.pk, self.outro.pk],
                 "data": str(self.data), "instrutor": "Marina", **dados}
        return self.suporte.post(URL, corpo, format="json")

    def abertas(self):
        return self.suporte.get(URL, {"empresa": "1"}).json()["previsoes"]

    def test_marca_varias_de_uma_vez(self):
        resposta = self.marcar()
        self.assertEqual(resposta.status_code, 201)
        self.assertEqual(resposta.json(), {"salvas": 4, "trocadas": 0, "ja_feitos": 0, "nao_se_aplica": 0})
        self.assertEqual(len(self.abertas()), 4)

    def test_nova_data_guarda_a_anterior_e_data_igual_nao_cria_historico(self):
        self.marcar()
        self.assertEqual(self.marcar().json()["trocadas"], 0)
        self.assertEqual(PrevisaoTreinamento.objects.count(), 4)
        self.assertEqual(self.marcar(instrutor="Caio").json()["trocadas"], 4)
        self.assertEqual((PrevisaoTreinamento.objects.count(), len(self.abertas())), (8, 4))

    def test_pula_o_que_nao_se_aplica_e_o_que_ja_foi_feito(self):
        DispensaTreinamento.objects.create(empresa_codigo="1", unidade_codigo="11", treinamento=self.outro)
        self.registrar(data=str(hoje()))
        resumo = self.marcar(data=str(hoje())).json()
        self.assertEqual((resumo["salvas"], resumo["nao_se_aplica"], resumo["ja_feitos"]), (2, 1, 1))

    def test_registrar_como_feito_tira_da_lista_e_cancelar_o_registro_devolve(self):
        self.marcar()
        registro = self.registrar(data=str(hoje())).json()["id"]
        self.assertEqual(len(self.abertas()), 3)
        self.suporte.delete(API + f"treinamentos/{registro}/")
        self.assertEqual(len(self.abertas()), 4)

    def test_excluir_guarda_quem_excluiu(self):
        self.marcar()
        primeira = self.abertas()[0]["id"]
        self.assertEqual(self.suporte.delete(URL + f"{primeira}/").status_code, 204)
        self.assertEqual(len(self.abertas()), 3)
        self.assertEqual(PrevisaoTreinamento.objects.get(pk=primeira).cancelado_por.username, "marina")
        self.assertEqual(self.suporte.delete(URL + f"{primeira}/").status_code, 400)

    def test_recusa_dados_errados(self):
        for erro in ({"empresa": "9"}, {"unidades": []}, {"treinamentos": []}, {"data": ""}, {"instrutor": ""},
                     {"data": str(hoje() - timedelta(days=1))}, {"data": f"{hoje().year + 2}-01-10"}):
            self.assertEqual(self.marcar(**erro).status_code, 400, erro)
        self.assertFalse(PrevisaoTreinamento.objects.exists())
