"""Botão Editar do painel: quem vê, quem salva para todos e o que é aceito."""
from .models import PainelGrafico
from .test_homologacao import API, Base, cliente, pessoa

URL = API + "painel/graficos/"
CONFIG = {"titulo": "Meu gráfico", "tipo": "rosca", "grupo": "uniao", "metricas": ["realizados"], "de": 0, "ate": 11,
          "uniao": "", "paleta": "azul", "col": 6, "empilhar": False, "rotulos": True, "dividir": ""}


class PainelGraficosTests(Base):
    def setUp(self):
        super().setUp()
        self.gestor = cliente(pessoa("gestor", permissoes={"consulta_treinamentos": ["consulta", "alteracao"]}))
        self.leitor = cliente(pessoa("leitor", permissoes={"consulta_treinamentos": ["consulta"]}))

    def salvar(self, cli, chave="uniao", **mudancas):
        return cli.post(URL, {"chave": chave, "config": {**CONFIG, **mudancas}}, format="json")

    def test_quem_tem_alteracao_salva_para_todos(self):
        self.assertEqual(self.salvar(self.gestor).status_code, 200)
        visto = self.leitor.get(URL).json()
        self.assertEqual((visto["graficos"]["uniao"]["titulo"], visto["pode_salvar"]), ("Meu gráfico", False))
        self.assertTrue(self.gestor.get(URL).json()["pode_salvar"])
        self.assertEqual(PainelGrafico.objects.get().atualizado_por.username, "gestor")

    def test_quem_so_consulta_nao_salva_nem_volta_ao_original(self):
        self.salvar(self.gestor)
        self.assertEqual(self.salvar(self.leitor, titulo="Outro").status_code, 403)
        self.assertEqual(self.leitor.delete(URL + "?chave=uniao").status_code, 403)
        self.assertEqual(PainelGrafico.objects.get().config["titulo"], "Meu gráfico")

    def test_voltar_ao_original(self):
        self.salvar(self.gestor)
        self.assertEqual(self.gestor.delete(URL + "?chave=uniao").status_code, 200)
        self.assertEqual(self.gestor.get(URL).json()["graficos"], {})

    def test_recusa_o_que_a_tela_nao_sabe_desenhar(self):
        errados = [{"tipo": "pizza"}, {"col": "6"}, {"de": True}, {"metricas": []}, {"metricas": ["cpf"]},
                   {"titulo": "x" * 81}, {"qualquer": 1}]
        for mudanca in errados:
            with self.subTest(mudanca=mudanca):
                self.assertEqual(self.salvar(self.gestor, **mudanca).status_code, 400)
        self.assertEqual(self.salvar(self.gestor, chave="outro").status_code, 400)
        self.assertFalse(PainelGrafico.objects.exists())

    def test_cadastro_antigo_nao_ganha_o_salvar_sozinho(self):
        antigo = cliente(pessoa("antigo", permissoes={}, telas=["consulta_treinamentos"]))
        self.assertEqual(antigo.get(URL).json()["pode_salvar"], False)
