from datetime import date

from django.test import SimpleTestCase

from .conciliacao import conciliar, parear_grafias


def vida(codigo, nome, empresa="1", situacao="Ativo"):
    return {"empresa_codigo": empresa, "empresa": "Empresa", "funcionario_codigo": str(codigo), "unidade": "Unidade", "unidade_codigo": "10",
            "nome": nome, "admissao": date(2020, 1, 1), "situacao": situacao, "inativacao": None, "ultimo_exame": None, "tipo_ultimo_exame": ""}


def pessoa(nome):
    return {"nome": nome, "cpf": "", "aba": "Plan1", "empresa": ""}


class GrafiaParecidaTest(SimpleTestCase):
    def test_erro_de_digitacao_confere(self):
        r = conciliar([pessoa("Marissa Prado de Souza")], [vida(1, "Marisa Prado de Souza")])
        self.assertEqual((len(r["conferem"]), len(r["avisar"]), len(r["inversos"])), (1, 0, 0))
        self.assertEqual(r["totais"]["grafia_parecida"], 1)
        self.assertEqual((r["grafia_parecida"][0]["nome_soc"], r["grafia_parecida"][0]["nome_contabilidade"]),
                         ("Marisa Prado de Souza", "Marissa Prado de Souza"))

    def test_tres_letras_de_diferenca_nao_junta(self):
        r = conciliar([pessoa("Beatriz Cristina Souza Dos Santos")], [vida(1, "Beatriz Cristina Souza Dos Santos Lima")])
        self.assertEqual((len(r["conferem"]), len(r["avisar"]), len(r["inversos"])), (0, 1, 1))
        self.assertEqual(r["grafia_parecida"], [])

    def test_nome_curto_com_duas_letras_nao_junta(self):
        r = conciliar([pessoa("Ana Maria Souza")], [vida(1, "Ana Paulo Souza")])  # 2 letras, mas semelhança < 95%
        self.assertEqual((len(r["conferem"]), len(r["avisar"]), len(r["inversos"])), (0, 1, 1))

    def test_dois_candidatos_parecidos_nenhum_e_juntado(self):
        r = conciliar([pessoa("Camilla Oliveira Xavier Lima")], [vida(1, "Camila Oliveira Xavier Lima"), vida(2, "Camilla Oliveira Xavier Lime")])
        self.assertEqual(r["grafia_parecida"], [])
        self.assertEqual(len(r["avisar"]), 2)

    def test_dois_da_contabilidade_para_um_do_soc_nenhum_e_juntado(self):
        r = conciliar([pessoa("Maria Aparecida Souza Lima"), pessoa("Maria Aparecida Souza Limo")], [vida(1, "Maria Aparecida Souza Lime")])
        self.assertEqual(r["grafia_parecida"], [])
        self.assertEqual((len(r["avisar"]), len(r["inversos"])), (1, 2))

    def test_quem_e_inativo_no_soc_nao_entra(self):
        # a Contabilidade tem o nome de um inativo do SOC: já tem explicação, não vira "grafia parecida"
        inativos = {"MARISSA PRADO DE SOUZA": (date(2023, 2, 14), False)}
        r = conciliar([pessoa("Marissa Prado de Souza")], [vida(1, "Marisa Prado de Souza")], inativos_fora=inativos)
        self.assertEqual(r["grafia_parecida"], [])
        self.assertEqual(len(r["inativos_fora"]), 1)

    def test_nome_exato_continua_conferindo_sem_virar_par(self):
        r = conciliar([pessoa("Maria Souza Lima")], [vida(1, "Maria Souza Lima")])
        self.assertEqual((len(r["conferem"]), r["totais"]["grafia_parecida"]), (1, 0))

    def test_a_conta_da_planilha_continua_fechando(self):
        r = conciliar([pessoa("Marissa Prado de Souza"), pessoa("Fulano Sem Par No Soc")], [vida(1, "Marisa Prado de Souza"), vida(2, "Outra Pessoa Do Soc")])
        t = r["totais"]
        # a planilha tem 2 nomes: 1 par (grafia parecida) que confere + 1 sem par no SOC
        self.assertEqual(t["contabilidade"], t["grafia_parecida"] + t["inversos"] + t["inativos_fora"] + t["fora_janela"])
        self.assertEqual(t["soc"], len(r["conferem"]) + t["avisar"] + t["avulso"])

    def test_parear_so_pares_unicos(self):
        self.assertEqual(parear_grafias(["marissa prado de souza"], ["marisa prado de souza"])[0][:2],
                         ("marissa prado de souza", "marisa prado de souza"))
        self.assertEqual(parear_grafias([], ["x"]), [])
