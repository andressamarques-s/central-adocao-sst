from datetime import date

from django.test import SimpleTestCase

from .conciliacao import conciliar


def vida(codigo, nome):
    return {"empresa_codigo": "1", "empresa": "Empresa", "funcionario_codigo": str(codigo), "unidade": "Unidade", "unidade_codigo": "10",
            "nome": nome, "admissao": date(2020, 1, 1), "situacao": "Ativo", "inativacao": None, "ultimo_exame": None, "tipo_ultimo_exame": ""}


def pessoa(nome):
    return {"nome": nome, "cpf": "", "aba": "Plan1", "empresa": ""}


JANELA = (date(2026, 8, 25), date(2026, 9, 25))
ATIVO = {"MARIA SOUZA LIMA": (date(2026, 9, 14), "Empresa B", "Unidade B", None)}
INATIVO = {"MARIA SOUZA LIMA": (date(2023, 2, 14), False)}


class AtivosForaDaContagemTest(SimpleTestCase):
    def test_so_cadastro_ativo_nao_e_nao_encontrado(self):
        r = conciliar([pessoa("Maria Souza Lima")], [vida(1, "Outra Pessoa")], competencia=JANELA, ativos_fora=ATIVO)
        self.assertEqual((len(r["ativos_fora_contagem"]), len(r["inversos"]), len(r["inativos_fora"])), (1, 0, 0))
        self.assertIn("Ativa no SOC", r["ativos_fora_contagem"][0]["observacao"])
        self.assertIn("Empresa B / Unidade B", r["ativos_fora_contagem"][0]["observacao"])
        self.assertIn("14/09/2026", r["ativos_fora_contagem"][0]["observacao"])

    def test_ultima_alteracao_dentro_da_competencia_aparece_na_observacao(self):
        dentro = {"MARIA SOUZA LIMA": (date(2020, 1, 1), "Empresa B", "Unidade B", date(2026, 9, 10))}
        r = conciliar([pessoa("Maria Souza Lima")], [vida(1, "Outra Pessoa")], competencia=JANELA, ativos_fora=dentro)
        self.assertIn("cadastro alterado em 10/09/2026, dentro da competência", r["ativos_fora_contagem"][0]["observacao"])

    def test_ultima_alteracao_fora_da_competencia_nao_aparece(self):
        antes = {"MARIA SOUZA LIMA": (date(2020, 1, 1), "Empresa B", "Unidade B", date(2026, 3, 10))}
        r = conciliar([pessoa("Maria Souza Lima")], [vida(1, "Outra Pessoa")], competencia=JANELA, ativos_fora=antes)
        self.assertNotIn("alterado em", r["ativos_fora_contagem"][0]["observacao"])

    def test_cadastro_inativo_e_ativo_ao_mesmo_tempo_esta_ativa(self):
        r = conciliar([pessoa("Maria Souza Lima")], [vida(1, "Outra Pessoa")], competencia=JANELA, inativos_fora=INATIVO, ativos_fora=ATIVO)
        self.assertEqual((len(r["ativos_fora_contagem"]), len(r["inativos_fora"])), (1, 0))

    def test_so_inativo_continua_inativa(self):
        r = conciliar([pessoa("Maria Souza Lima")], [vida(1, "Outra Pessoa")], competencia=JANELA, inativos_fora=INATIVO)
        self.assertEqual((len(r["inativos_fora"]), len(r["ativos_fora_contagem"])), (1, 0))

    def test_admitido_depois_do_fechamento_tem_prioridade(self):
        r = conciliar([pessoa("Maria Souza Lima")], [vida(1, "Outra Pessoa")], competencia=JANELA, inativos_fora=INATIVO,
                      admitidos_depois={"MARIA SOUZA LIMA": date(2026, 9, 28)}, ativos_fora=ATIVO)
        self.assertEqual((len(r["fora_janela"]), len(r["ativos_fora_contagem"]), len(r["inativos_fora"])), (1, 0, 0))

    def test_quem_esta_na_contagem_confere(self):
        r = conciliar([pessoa("Maria Souza Lima")], [vida(1, "Maria Souza Lima")], competencia=JANELA, inativos_fora=INATIVO, ativos_fora=ATIVO)
        self.assertEqual((len(r["conferem"]), len(r["ativos_fora_contagem"]), len(r["inativos_fora"])), (1, 0, 0))

    def test_a_conta_da_planilha_fecha_com_a_nova_categoria(self):
        r = conciliar([pessoa("Maria Souza Lima"), pessoa("Fulano Sem Par")], [vida(1, "Outra Pessoa")], competencia=JANELA, ativos_fora=ATIVO)
        t = r["totais"]
        # 2 nomes na planilha, nenhum na contagem: 1 sem par nenhum + 1 ativa no SOC fora da contagem
        self.assertEqual(t["contabilidade"], t["inversos"] + t["inativos_fora"] + t["fora_janela"] + t["ativos_fora_contagem"])
        self.assertEqual((t["inversos"], t["ativos_fora_contagem"]), (1, 1))
