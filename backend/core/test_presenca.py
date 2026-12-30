"""Presença em treinamento: leitura da planilha do Suporte, painel, relatório (modelo do PDF) e e-mail ao campo."""
import io
import json
import re
import tempfile
import traceback
from datetime import date, datetime, timedelta, timezone as fuso
from pathlib import Path
from unittest import mock

import requests
from django.contrib.auth.models import User
from django.core import mail
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from core import presenca
from core.models import (CampoInstitucional, EnvioPresenca, ExecucaoSincronizacao, FiltroPresenca, Modulo, PerfilAcesso,
                         PresencaPlanilha, Uniao)

CABECALHO = ["DATA", "NOME", "CPF", "CAMPO", "UNIDADE", "PROFISSIONAL", "TREINAMENTO"]
AGORA = datetime(2027, 1, 11, 9, 0, tzinfo=fuso.utc)
MAILERS = {"enfermagem": {"BACKEND": "django.core.mail.backends.locmem.EmailBackend"}}
CAIXAS = {"enfermagem": "suporte@central.org"}


def planilha(*linhas):
    return [["Base de dados (Suporte)"], CABECALHO, *linhas]


def carregar(*linhas):
    registros, _ = presenca.converter(planilha(*linhas))
    presenca.gravar(registros, AGORA)


class LeituraTests(TestCase):
    def test_acha_o_cabecalho_pelo_nome_e_nao_pela_ordem(self):
        linhas = [["x"], ["TREINAMENTO", "unidade", "Campo", "nome", "data", "Cpf"],
                  ["NR 1", "Unidade A", "ay1", "Ana", "05/01/2027", "123.456.789-09"]]
        [r], _ = presenca.converter(linhas)
        self.assertEqual((r["campo"], r["data"], r["cpf"], r["linha"]), ("AY1", date(2027, 1, 5), "12345678909", 3))

    def test_regra_do_robo_antigo_nome_data_e_treinamento_valem_um_registro(self):
        registros, descartadas = presenca.converter(planilha(
            ["05/01/2027", "Ana Souza", "", "AY1", "U1", "P1", "NR 1"],
            ["05/01/2027", "ANA  SOUZA", "111.111.111-11", "AY1", "U1", "P1", "nr 1"],   # mesma pessoa, grafia diferente
            ["06/01/2027", "Ana Souza", "", "AY1", "U1", "P1", "NR 1"],                    # outro dia: vale
            ["07/01/2027", "", "", "AY1", "U1", "P1", "NR 1"]))                            # sem nome e sem CPF: fora
        self.assertEqual(len(registros), 2)
        self.assertEqual(descartadas, 2)

    def test_sem_nome_usa_o_cpf_e_cpf_so_digitos(self):
        [r], _ = presenca.converter(planilha(["05/01/2027", "", "123.456.789-09", "AY1", "U1", "P", "NR 1"]))
        self.assertEqual((r["nome"], r["cpf"]), ("", "12345678909"))

    def test_coluna_obrigatoria_faltando_da_erro_claro(self):
        with self.assertRaisesMessage(ValueError, "TREINAMENTO"):
            presenca.converter([["DATA", "NOME", "CAMPO", "UNIDADE"], ["05/01/2027", "Ana", "AY1", "U1"]])

    def test_sem_cabecalho_o_erro_mostra_os_titulos_da_primeira_linha(self):
        with self.assertRaises(ValueError) as erro:
            presenca.converter([["lixo", "termo_aceite", "nome", "12345678909"], ["a", "b", "Ana", "x"]])
        mensagem = str(erro.exception)
        self.assertIn("termo_aceite", mensagem)
        self.assertNotIn("12345678909", mensagem)   # só títulos, nada que pareça dado de pessoa
        self.assertIn("Linhas lidas: 2", mensagem)

    def test_cabecalho_real_da_aba_base_de_dados_suporte(self):
        """Os títulos que o robô do Apps Script grava (com sublinhado) e a data com hora, sem zero à esquerda."""
        cabecalho = ["data_hora", "termo_aceite", "nome", "cpf", "sigla_campo", "unidade", "area_servico", "profissional",
                     "servico_prestado", "nivel_satisfacao_equipe", "nivel_satisfacao_profissional", "resolvido", "treinamento",
                     "avaliacao_treinamento", "avaliacao_profissional", "nps_recomendacao", "observacao", "telefone"]
        linha = ["5/1/2027 14:32:10", "Sim", "Ana Souza", "123.456.789-09", "ay1", "Unidade A", "SST", "Paulo", "x", "5", "5", "Sim",
                 "NR 1", "5", "5", "10", "obs", "41999990000"]
        [r], _ = presenca.converter([cabecalho, linha])
        self.assertEqual((r["data"], r["campo"], r["area"], r["unidade"], r["profissional"], r["treinamento"], r["tipo_unidade"]),
                         (date(2027, 1, 5), "AY1", "SST", "Unidade A", "Paulo", "NR 1", ""))

    def test_colunas_opcionais_area_e_tipo_de_unidade(self):
        linhas = [CABECALHO + ["AREA", "TIPO DE UNIDADE"], ["05/01/2027", "Ana", "", "AY1", "U1", "P", "NR 1", "SST", "Escola"]]
        [r], _ = presenca.converter(linhas)
        self.assertEqual((r["area"], r["tipo_unidade"]), ("SST", "Escola"))


@mock.patch.dict("os.environ", {"PRESENCA_URL": "https://script.google.com/macros/s/ABC/exec", "PRESENCA_TOKEN": "segredo"})
class AppsScriptTests(TestCase):
    """Leitura pela página do Apps Script da planilha (conta Google comum, sem Google Cloud)."""

    def resposta(self, corpo=None, json_invalido=False):
        r = mock.Mock()
        r.raise_for_status.return_value = None
        r.status_code, r.url = 200, "https://accounts.google.com/v3/signin/identifier?continue=x"
        r.text = "<html><head><title>Fazer login</title><style>a{}</style></head><body>Faça login</body></html>"
        if json_invalido:
            r.json.side_effect = ValueError("html")
        else:
            r.json.return_value = corpo
        return r

    def test_devolve_as_linhas_e_manda_o_token(self):
        with mock.patch("requests.get", return_value=self.resposta({"valores": [["DATA", "NOME"], ["05/01/2027", "Ana"]]})) as get:
            self.assertEqual(presenca.ler_planilha(), [["DATA", "NOME"], ["05/01/2027", "Ana"]])
        self.assertEqual(get.call_args.kwargs["params"], {"token": "segredo"})

    def test_erro_do_script_vira_mensagem(self):
        with mock.patch("requests.get", return_value=self.resposta({"erro": "não autorizado"})):
            with self.assertRaisesMessage(ValueError, "não autorizado"):
                presenca.ler_planilha()

    def test_resposta_que_nao_e_json_explica_a_implantacao(self):
        with mock.patch("requests.get", return_value=self.resposta(json_invalido=True)):
            with self.assertRaises(ValueError) as erro:
                presenca.ler_planilha()
        mensagem = str(erro.exception)
        self.assertIn("Qualquer pessoa", mensagem)
        self.assertIn("Título: Fazer login", mensagem)
        self.assertNotIn("signin", mensagem)   # não mostra o endereço

    def test_so_aceita_endereco_do_apps_script(self):
        with mock.patch.dict("os.environ", {"PRESENCA_URL": "https://exemplo.com/x"}):
            with self.assertRaises(presenca.PlanilhaNaoConfigurada):
                presenca.ler_planilha()

    def test_sem_token_pede_o_token(self):
        with mock.patch.dict("os.environ", {"PRESENCA_TOKEN": ""}):
            with self.assertRaisesMessage(presenca.PlanilhaNaoConfigurada, "PRESENCA_TOKEN"):
                presenca.ler_planilha()


@mock.patch.dict("os.environ", {"PRESENCA_URL": "https://script.google.com/macros/s/ABC123/exec",
                               "PRESENCA_TOKEN": "segredo-do-token"})
class ErroSemSegredoTests(TestCase):
    def test_erro_de_rede_nao_leva_o_token_para_o_log_nem_para_o_banco(self):
        falha = requests.ConnectionError(
            "Max retries exceeded with url: /macros/s/ABC123/exec?token=segredo-do-token (Caused by timeout)")
        with mock.patch("requests.get", side_effect=falha):
            try:
                presenca.sincronizar()
                self.fail("devia ter falhado")
            except requests.ConnectionError as erro:
                rastro = "".join(traceback.format_exception(erro))
        for texto in (rastro, ExecucaoSincronizacao.objects.get().mensagem):
            self.assertNotIn("segredo-do-token", texto)
            self.assertNotIn("ABC123", texto)


class GravacaoTests(TestCase):
    def test_atualiza_remove_e_reaparece_sem_duplicar(self):
        carregar(["05/01/2027", "Ana", "", "AY1", "U1", "P1", "NR 1"], ["06/01/2027", "Bia", "", "AY1", "U2", "P1", "NR 1"])
        self.assertEqual(PresencaPlanilha.objects.count(), 2)
        # Bia some da planilha; Ana muda de unidade
        registros, _ = presenca.converter(planilha(["05/01/2027", "Ana", "", "AY1", "U9", "P1", "NR 1"]))
        total = presenca.gravar(registros, AGORA)
        self.assertEqual(total, {"novos": 0, "alterados": 1, "removidos": 1})
        self.assertEqual(presenca.ativos().get().unidade, "U9")
        # Bia volta
        registros, _ = presenca.converter(planilha(["05/01/2027", "Ana", "", "AY1", "U9", "P1", "NR 1"],
                                                   ["06/01/2027", "Bia", "", "AY1", "U2", "P1", "NR 1"]))
        total = presenca.gravar(registros, AGORA)
        self.assertEqual(total, {"novos": 0, "alterados": 1, "removidos": 0})
        self.assertEqual(PresencaPlanilha.objects.count(), 2)

    def test_ler_de_novo_sem_mudar_nada_nao_altera_nada(self):
        linhas = [["05/01/2027", "Ana", "", "AY1", "U1", "P1", "NR 1"]]
        carregar(*linhas)
        registros, _ = presenca.converter(planilha(*linhas))
        self.assertEqual(presenca.gravar(registros, AGORA), {"novos": 0, "alterados": 0, "removidos": 0})


class ConsultaTests(TestCase):
    def setUp(self):
        uniao = Uniao.objects.create(nome="UX1", nome_busca="UX1")
        CampoInstitucional.objects.create(sigla="AY1", nome="Associação Sul Paranaense", uniao=uniao, emails="resp@ay1.org")
        CampoInstitucional.objects.create(sigla="AX1", nome="Associação Central Paranaense", uniao=uniao)
        carregar(["05/01/2027", "Ana Souza", "111.444.777-35", "AY1", "U1", "Prof 1", "NR 1"],
                 ["06/01/2027", "Ana Souza", "111.444.777-35", "AY1", "U1", "Prof 1", "NR 5"],
                 ["08/01/2027", "Bia Lima", "", "AX1", "U2", "Prof 2", "NR 1"],
                 ["20/02/2027", "Caio Dias", "", "OUTRO", "U3", "Prof 2", "NR 1"])

    def test_filtros(self):
        n = lambda **f: presenca.filtrar(f).count()
        self.assertEqual(n(), 4)
        self.assertEqual(n(campos="AY1"), 2)
        self.assertEqual(n(campos="ay1|ax1"), 3)
        self.assertEqual(n(uniao=Uniao.objects.get().id), 3)          # só os campos da união
        self.assertEqual(n(inicio="2027-01-06", fim="2027-01-31"), 2)
        self.assertEqual(n(treinamentos=["NR 5"]), 1)
        self.assertEqual(n(profissionais="Prof 2"), 2)
        self.assertEqual(n(busca="u2"), 1)

    def test_painel_totais_serie_e_cpf_mascarado(self):
        p = presenca.painel({"inicio": "2027-01-01", "fim": "2027-01-10"})
        self.assertEqual(p["totais"], {"registros": 3, "colaboradores": 2, "unidades": 2, "treinamentos": 2})
        self.assertEqual([x["qtd"] for x in p["serie"]], [1, 1, 0, 1])          # 5, 6, 7 e 8 de janeiro
        self.assertFalse(p["por_mes"])
        self.assertEqual(p["tabela"][0]["cpf"], "***.***.***-35")
        self.assertNotIn("111.444", json.dumps(p, default=str))

    def test_painel_vira_mensal_quando_o_periodo_passa_de_31_dias(self):
        p = presenca.painel({})
        self.assertTrue(p["por_mes"])
        self.assertEqual([x["qtd"] for x in p["serie"]], [3, 1])

    def test_opcoes(self):
        o = presenca.opcoes()
        self.assertEqual([c["sigla"] for c in o["campos"]], ["AX1", "AY1", "OUTRO"])
        self.assertEqual(o["meses"][0]["valor"], "2027-02")
        self.assertEqual(o["meses"][1]["fim"], "2027-01-31")
        self.assertEqual(o["unioes"], [{"id": Uniao.objects.get().id, "nome": "UX1"}])

    def test_dados_do_relatorio_de_um_campo_e_de_uma_uniao(self):
        d = presenca.dados_do_relatorio({"campos": "AY1"})
        self.assertEqual((d["sigla"], d["associacao"]), ("AY1", "Associação Sul Paranaense"))
        self.assertEqual(d["registros"][0]["cpf"], "111.444.777-35")
        self.assertEqual(d["registros"][0]["data"], "05/01/2027")
        d = presenca.dados_do_relatorio({"uniao": Uniao.objects.get().id})
        self.assertEqual((d["sigla"], len(d["registros"])), ("UX1", 3))

    def test_html_leva_os_dados_e_texto_malicioso_nao_quebra_a_pagina(self):
        carregar(["05/01/2027", "Ana Souza", "111.444.777-35", "AY1", "U1", "Prof 1", "NR 1"],
                 ["09/01/2027", "</script><b>x", "", "AY1", "U1", "P", "NR 1"])
        html = presenca.renderizar_html(presenca.dados_do_relatorio({"campos": "AY1"}))
        self.assertEqual(html.count('<script id="dados" type="application/json">'), 1)
        bloco = re.search(r'<script id="dados" type="application/json">(.*?)</script>', html, re.S).group(1)
        self.assertNotIn("</script", bloco)
        self.assertIn("</script><b>x", [r["nome"] for r in json.loads(bloco)["registros"]])   # o texto chega inteiro
        self.assertIn("RELATÓRIO DE PRESENÇA", html)    # é o modelo aprovado
        self.assertNotIn("Voltar", html)

    def test_nome_do_arquivo(self):
        self.assertEqual(presenca.nome_do_arquivo({"sigla": "AY1"}, date(2027, 1, 1), date(2027, 1, 10)), "Relatório AY1 - 01-01-27 a 10-01-27.pdf")
        self.assertEqual(presenca.nome_do_arquivo({"sigla": "ABC"}, date(2026, 7, 1), date(2026, 7, 31)), "Relatório ABC - 07-26.pdf")   # mês inteiro
        self.assertEqual(presenca.nome_do_arquivo({"sigla": "ABC"}, date(2026, 2, 1), date(2026, 2, 28)), "Relatório ABC - 02-26.pdf")
        self.assertEqual(presenca.nome_do_arquivo({"sigla": "ABC"}, date(2026, 7, 1), date(2026, 7, 30)), "Relatório ABC - 01-07-26 a 30-07-26.pdf")
        self.assertEqual(presenca.nome_do_arquivo({"sigla": "ABC"}, date(2026, 7, 15), date(2026, 7, 15)), "Relatório ABC - 15-07-26.pdf")
        self.assertEqual(presenca.nome_do_arquivo({"sigla": "UX1 / União: Sul"}, date(2026, 4, 24), date(2026, 12, 9)),
                         "Relatório UX1 União Sul - 24-04-26 a 09-12-26.pdf")
        self.assertEqual(presenca.nome_do_arquivo({"sigla": "por campo"}, date(2026, 7, 1), date(2026, 7, 31), "zip", prefixo="Relatórios"),
                         "Relatórios por campo - 07-26.zip")


def pessoa(login, telas, equipe=True, email=False):
    usuario = User.objects.create_user(login, password="x", first_name=login.title(), email=f"{login}@x.org")
    PerfilAcesso.objects.create(usuario=usuario, todas_empresas=equipe, pode_enviar_email=email, permissoes=telas)
    cli = APIClient()
    cli.force_login(User.objects.get(pk=usuario.pk))
    return cli


TUDO = {"presenca_painel": ["consulta"], "presenca_relatorio": ["consulta", "exportar"]}


class TabelaInteiraTests(TestCase):
    def setUp(self):
        carregar(*[[f"{d:02d}/01/2027", f"Pessoa {d}", "", "AY1", "U1", "P", "NR 1"] for d in range(1, 11)])

    def test_tabela_inteira_para_filtrar_na_tela(self):
        with mock.patch.object(presenca, "MAXIMO_NA_TABELA", 4):
            pagina = presenca.painel({}, 1)
            tudo = presenca.painel({}, 1, tudo=True)
        self.assertEqual((len(pagina["tabela"]), pagina["total_na_tabela"]), (4, 10))
        self.assertEqual((len(tudo["tabela"]), tudo["total_na_tabela"]), (10, 10))
        self.assertEqual(tudo["tabela"][0]["data_iso"], "2027-01-01")                 # a tela filtra datas por faixa

    def test_api_aceita_tudo(self):
        r = pessoa("t", {"presenca_painel": ["consulta"]}).get("/api/presenca/painel/?tudo=1")
        self.assertEqual(len(r.json()["tabela"]), 10)


class UnioesDoFiltroTests(TestCase):
    def test_unioes_pela_sigla_e_na_ordem(self):
        for nome in ["UX1 - UNIÃO SUL EXEMPLO", "UX4 - UNIÃO LESTE EXEMPLO", "UX9", "UX3 - UNIÃO NORDESTE EXEMPLO",
                     "UX2 - UNIÃO CENTRO-OESTE EXEMPLO", "REDE DE SAÚDE EXEMPLO", "UX8", "IX4", "MARCA EXEMPLO"]:
            u = Uniao.objects.create(nome=nome, nome_busca=nome.lower())
            CampoInstitucional.objects.create(sigla=nome.split(" - ")[0][:10].replace(" ", ""), nome="", uniao=u)
        self.assertEqual([u["nome"] for u in presenca.opcoes()["unioes"]],
                         ["UX2", "UX3", "UX9", "UX4", "UX1", "UX8", "IX4", "MARCA EXEMPLO", "REDE SAÚDE EXEMPLO"])


class SemTreinamentoTests(TestCase):
    """Presença sem treinamento informado aparece no Painel, mas não vai para a prévia, o PDF, o ZIP nem o e-mail."""

    def setUp(self):
        carregar(["05/01/2027", "Ana Souza", "", "AY1", "U1", "P1", "NR 1"],
                 ["06/01/2027", "Bruno Lima", "", "AY1", "U1", "P1", ""],
                 ["07/01/2027", "Carla Dias", "", "AX1", "U2", "P1", ""])

    def test_relatorio_nao_leva_quem_esta_sem_treinamento(self):
        d = presenca.dados_do_relatorio({})
        self.assertEqual([r["nome"] for r in d["registros"]], ["Ana Souza"])
        self.assertNotIn("Sem treinamento", json.dumps(d, ensure_ascii=False))   # os dados que vão para o modelo

    def test_painel_totais_ignoram_sem_treinamento_mas_a_tabela_mostra_todos(self):
        p = presenca.painel({})
        self.assertEqual(p["totais"]["registros"], 1)
        self.assertEqual(p["total_na_tabela"], 3)

    def test_zip_nao_gera_pdf_de_campo_so_com_presenca_sem_treinamento(self):
        with mock.patch.object(presenca, "gerar_pdfs", side_effect=lambda lista: [b"pdf" for _ in lista]):
            _, quantos = presenca.zip_de_todos_os_campos({})
        self.assertEqual(quantos, 1)   # só AY1; AX1 só tem presença sem treinamento


class GraficosDoPainelTests(TestCase):
    """Os gráficos do Painel usam as mesmas contas do modelo do relatório (PDF)."""

    def carregar_com_area(self, *linhas):
        cab = CABECALHO + ["AREA_SERVICO", "TIPO DE UNIDADE"]
        registros, _ = presenca.converter([["Base de dados (Suporte)"], cab, *linhas])
        presenca.gravar(registros, AGORA)

    def setUp(self):
        d = ["05/01/2027", "", "AY1", "P1"]
        self.carregar_com_area(
            [d[0], "Ana", "", "AY1", "Unidade 2", "P1", "Treinamento 11", "SST", "Escolas"],
            [d[0], "Bia", "", "AY1", "Unidade 2", "P1", "Treinamento 11", "SST", "Escolas"],
            [d[0], "Caio", "", "AY1", "Unidade 10", "P1", "Treinamento 2", "SUX", "Hospitais"],
            [d[0], "Davi", "", "AY1", "Unidade 10", "P1", "Treinamento 2", "SUX", "Hospitais"],
            [d[0], "Eva", "", "AY1", "Unidade 3", "P1", "Treinamento 3", "AMX", "Hospitais"],
            [d[0], "Fabio", "", "AY1", "Unidade 3", "P1", "Treinamento 4", "XYZ", "Hospitais"],
            [d[0], "Gil", "", "AY1", "Unidade 4", "P1", "Treinamento 5", "", ""],
            [d[0], "Hugo", "", "AY1", "Unidade 4", "P1", "", "", ""])   # sem treinamento: fora dos gráficos

    def graficos(self):
        return presenca.painel({})["graficos"]

    def test_sem_treinamento_fica_de_fora_e_e_contado_a_parte(self):
        g = self.graficos()
        self.assertEqual((g["base"], g["sem_treinamento"]), (7, 1))
        self.assertEqual(presenca.painel({})["totais"]["registros"], 7)   # os totais do topo também ignoram sem treinamento
        self.assertEqual(presenca.painel({})["total_na_tabela"], 8)       # a tabela continua com todas

    def test_treinamentos_do_maior_para_o_menor_com_empate_em_ordem_natural(self):
        nomes = [t["nome"] for t in self.graficos()["treinamentos"]]
        self.assertEqual(nomes[:2], ["Treinamento 2", "Treinamento 11"])   # 2 antes de 11, mesmo empatados (2 registros cada)
        self.assertEqual(nomes[2:], ["Treinamento 3", "Treinamento 4", "Treinamento 5"])

    def test_porcentagem_e_sobre_os_registros_que_entram(self):
        t = self.graficos()["treinamentos"][0]
        self.assertEqual((t["qtd"], t["pct"]), (2, round(2 * 100 / 7, 1)))

    def test_tres_maiores_concentram(self):
        g = self.graficos()
        self.assertEqual(g["concentracao_treinamentos"], int((2 + 2 + 1) * 100 / 7 + 0.5))   # 5 de 7: 71%

    def test_com_ate_tres_treinamentos_nao_ha_concentracao(self):
        PresencaPlanilha.objects.filter(treinamento__in=["Treinamento 3", "Treinamento 4", "Treinamento 5"]).delete()
        self.assertIsNone(self.graficos()["concentracao_treinamentos"])

    def test_areas_na_ordem_do_modelo_e_cor_fixa_pela_sigla(self):
        areas = self.graficos()["areas"]
        self.assertEqual([(a["sigla"], a["cor"]) for a in areas], [("SUX", 2), ("SST", 3), ("AMX", 0), ("XYZ", 4)])
        self.assertEqual(next(a for a in areas if a["sigla"] == "SST")["nome"], "Saúde e Segurança do Trabalho")
        self.assertEqual(sum(a["qtd"] for a in areas), 6)   # quem não tem área não entra na rosca
        self.assertEqual(self.graficos()["total_areas"], 6)

    def test_treinamento_leva_a_cor_da_sua_area(self):
        cores = {t["nome"]: t["cor"] for t in self.graficos()["treinamentos"]}
        self.assertEqual((cores["Treinamento 2"], cores["Treinamento 11"], cores["Treinamento 3"]), (2, 3, 0))
        self.assertEqual(cores["Treinamento 5"], 5)   # sem área: cinza

    def test_unidades_e_tipos(self):
        g = self.graficos()
        self.assertEqual([(u["nome"], u["qtd"]) for u in g["unidades"]],
                         [("Unidade 2", 2), ("Unidade 3", 2), ("Unidade 10", 2), ("Unidade 4", 1)])   # empate: 2, 3, 10 em ordem natural
        self.assertEqual([(t["nome"], t["qtd"]) for t in g["tipos"]], [("Hospitais", 4), ("Escolas", 2)])

    def test_respeita_os_filtros_do_painel(self):
        g = presenca.painel({"unidades": ["Unidade 2"]})["graficos"]
        self.assertEqual((g["base"], len(g["unidades"])), (2, 1))

    def test_sem_dados(self):
        PresencaPlanilha.objects.all().delete()
        g = self.graficos()
        self.assertEqual((g["base"], g["treinamentos"], g["unidades"], g["areas"]), (0, [], [], []))
        self.assertIsNone(g["concentracao_treinamentos"])

    def test_relatorio_lista_as_areas_sempre_na_mesma_ordem(self):
        d = presenca.dados_do_relatorio({})
        self.assertEqual(list(d["areas"]), ["SUX", "SST", "AMX"])   # XYZ não tem nome por extenso; o modelo a acrescenta sozinho


class SelecaoNosGraficosTests(TestCase):
    """Clicar num gráfico do Painel filtra a tela toda (como no Power BI), menos o próprio gráfico."""

    def setUp(self):
        cab = CABECALHO + ["AREA_SERVICO", "TIPO DE UNIDADE"]
        linhas = [
            ["05/03/2027", "Ana", "", "AY1", "U1", "P1", "NR 1", "SST", "Escolas"],
            ["06/03/2027", "Bia", "", "AY1", "U1", "P1", "NR 1", "SST", "Escolas"],
            ["10/04/2027", "Caio", "", "AY1", "U2", "P1", "NR 2", "SUX", "Hospitais"],
            ["11/04/2027", "Davi", "", "AY1", "U2", "P1", "NR 2", "SUX", "Hospitais"],
            ["12/05/2027", "Eva", "", "AY1", "U3", "P1", "NR 3", "AMX", "Hospitais"],
            ["13/05/2027", "Fabio", "", "AY1", "U3", "P1", "", "", ""],   # sem treinamento
        ]
        registros, _ = presenca.converter([["Base de dados (Suporte)"], cab, *linhas])
        presenca.gravar(registros, AGORA)

    def qtd_serie(self, r):
        return {x["data"]: x["qtd"] for x in r["serie"]}

    def test_serie_nao_conta_presenca_sem_treinamento(self):
        r = presenca.painel({})
        self.assertEqual(sum(x["qtd"] for x in r["serie"]), 5)       # 6 linhas, 1 sem treinamento
        self.assertEqual(r["totais"]["registros"], 5)                # os totais ignoram sem treinamento; a tabela continua com todas
        self.assertEqual(r["total_na_tabela"], 6)

    def test_clicar_num_mes_filtra_totais_tabela_e_demais_graficos_mas_nao_a_propria_serie(self):
        r = presenca.painel({"sel_inicio": "2027-04-01", "sel_fim": "2027-04-30"})
        self.assertEqual(r["totais"]["registros"], 2)
        self.assertEqual({l["nome"] for l in r["tabela"]}, {"Caio", "Davi"})
        self.assertEqual([t["nome"] for t in r["graficos"]["treinamentos"]], ["NR 2"])
        self.assertEqual([u["nome"] for u in r["graficos"]["unidades"]], ["U2"])
        self.assertEqual(len([x for x in r["serie"] if x["qtd"]]), 3)   # a série segue mostrando todos os dias com presença

    def test_clicar_num_treinamento_o_proprio_ranking_continua_completo(self):
        r = presenca.painel({"sel_treinamento": "NR 1"})
        self.assertEqual([t["nome"] for t in r["graficos"]["treinamentos"]], ["NR 1", "NR 2", "NR 3"])   # só destaca; não some com os outros
        self.assertEqual([u["nome"] for u in r["graficos"]["unidades"]], ["U1"])                          # os outros gráficos filtram
        self.assertEqual(r["totais"]["registros"], 2)

    def test_clicar_numa_area_mantem_a_cor_das_areas(self):
        r = presenca.painel({"sel_area": "SUX"})
        cores = {a["sigla"]: a["cor"] for a in r["graficos"]["areas"]}
        self.assertEqual(cores, {"SUX": 2, "SST": 3, "AMX": 0})          # a rosca segue completa e com as mesmas cores
        self.assertEqual([t["nome"] for t in r["graficos"]["treinamentos"]], ["NR 2"])
        self.assertEqual(r["graficos"]["treinamentos"][0]["cor"], 2)      # NR 2 é do SUX (vermelho) mesmo sozinho

    def test_escolhas_em_graficos_diferentes_se_somam(self):
        r = presenca.painel({"sel_tipo": "Hospitais", "sel_unidade": "U3"})
        self.assertEqual({l["nome"] for l in r["tabela"]}, {"Eva"})       # Fabio é da U3 mas não tem tipo
        self.assertEqual(r["totais"]["registros"], 1)

    def test_soma_com_os_filtros_da_tela(self):
        r = presenca.painel({"unidades": ["U1", "U2"], "sel_tipo": "Hospitais"})
        self.assertEqual({l["nome"] for l in r["tabela"]}, {"Caio", "Davi"})

    def test_sem_unidade(self):
        PresencaPlanilha.objects.filter(unidade="U1").update(unidade="")
        r = presenca.painel({"sel_unidade": "Sem unidade"})
        self.assertEqual({l["nome"] for l in r["tabela"]}, {"Ana", "Bia"})

    def test_api_aceita_a_selecao(self):
        usuario = User.objects.create_user("u", password="x")
        PerfilAcesso.objects.create(usuario=usuario, todas_empresas=True, permissoes={"presenca_painel": ["consulta"]})
        c = APIClient()
        c.force_authenticate(usuario)
        r = c.get("/api/presenca/painel/", {"tudo": 1, "sel_treinamento": "NR 3"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual([l["nome"] for l in r.json()["tabela"]], ["Eva"])

    def test_relatorio_ignora_a_selecao(self):
        d = presenca.dados_do_relatorio({"sel_treinamento": "NR 3"})
        self.assertEqual(len(d["registros"]), 5)


class SiglaDaAreaTests(TestCase):
    def test_area_por_extenso_vira_so_a_sigla(self):
        f = presenca.sigla_da_area
        self.assertEqual(f("AMX - Assitência Médica Exemplo"), "AMX")
        self.assertEqual(f("GPX – Gestão de Planos"), "GPX")
        self.assertEqual(f("  SST   - Saúde e Segurança do Trabalho "), "SST")
        self.assertEqual((f("SUX"), f("sux"), f("")), ("SUX", "sux", ""))   # só vira sigla quando já vem em maiúsculas
        self.assertEqual(f("Suporte de Sistemas"), "Suporte de Sistemas")   # texto comum fica como está

    def test_ao_ler_a_planilha_a_area_vira_sigla_e_ganha_a_cor_fixa(self):
        cab = ["DATA", "NOME", "CPF", "CAMPO", "UNIDADE", "PROFISSIONAL", "TREINAMENTO", "AREA"]
        linhas = [cab, ["02/01/2027", "Ana Souza", "111", "AY1", "U1", "Maria", "NR 1", "AMX - Assitência Médica Exemplo"]]
        registros, _ = presenca.converter(linhas)
        self.assertEqual(registros[0]["area"], "AMX")
        g = presenca.resumo_dos_graficos([{"treinamento": "NR 1", "unidade": "U1", "area": "AMX", "tipo_unidade": ""}])
        self.assertEqual([(a["sigla"], a["nome"], a["cor"]) for a in g["areas"]], [("AMX", "Assistência Médica Exemplo", 0)])


class PeriodoTodosTests(TestCase):
    """Com o período em "Todos", o e-mail e o nome do arquivo usam a primeira e a última data dos registros."""

    def setUp(self):
        carregar(["12/01/2027", "Ana Souza", "", "AY1", "U1", "P1", "NR 1"],
                 ["03/02/2027", "Bruno Lima", "", "AY1", "U1", "P1", "NR 1"],
                 ["01/01/2020", "Carla Dias", "", "AY1", "U1", "P1", ""],     # sem treinamento: não conta
                 ["20/03/2027", "Davi Reis", "", "AX1", "U2", "P1", "NR 1"])

    def test_sem_periodo_usa_a_primeira_e_a_ultima_data_do_campo(self):
        self.assertEqual(presenca.periodo_efetivo({"campos": ["AY1"]}), (date(2027, 1, 12), date(2027, 2, 3)))
        self.assertEqual(presenca.periodo_efetivo({}), (date(2027, 1, 12), date(2027, 3, 20)))

    def test_periodo_escolhido_manda_e_so_o_que_falta_e_completado(self):
        self.assertEqual(presenca.periodo_efetivo({"campos": ["AY1"], "inicio": "2027-02-01", "fim": "2027-02-28"}),
                         (date(2027, 2, 1), date(2027, 2, 28)))
        self.assertEqual(presenca.periodo_efetivo({"campos": ["AY1"], "inicio": "2027-02-01"}), (date(2027, 2, 1), date(2027, 2, 3)))

    def test_texto_do_email_e_nome_do_arquivo_saem_com_as_datas(self):
        inicio, fim = presenca.periodo_efetivo({"campos": ["AY1"]})
        assunto, corpo = presenca.texto_do_email("AY1", inicio, fim)
        self.assertIn("12/01/2027 a 03/02/2027", assunto)
        self.assertIn("de 12/01/2027 a 03/02/2027", corpo)
        self.assertEqual(presenca.nome_do_arquivo({"sigla": "AY1"}, inicio, fim), "Relatório AY1 - 12-01-27 a 03-02-27.pdf")

    def test_zip_nomeia_cada_pdf_com_as_datas_do_proprio_campo(self):
        import zipfile
        with mock.patch.object(presenca, "gerar_pdfs", side_effect=lambda lista: [b"pdf" for _ in lista]):
            conteudo, _ = presenca.zip_de_todos_os_campos({})
        self.assertEqual(sorted(zipfile.ZipFile(io.BytesIO(conteudo)).namelist()),
                         ["Relatório AX1 - 20-03-27.pdf", "Relatório AY1 - 12-01-27 a 03-02-27.pdf"])


class ApiTests(TestCase):
    def setUp(self):
        CampoInstitucional.objects.create(sigla="AY1", nome="Associação Sul Paranaense", emails="resp@ay1.org")
        carregar(["05/01/2027", "Ana Souza", "111.444.777-35", "AY1", "U1", "Prof 1", "NR 1"],
                 ["08/01/2027", "Bia Lima", "222.555.888-46", "AX1", "U2", "Prof 2", "NR 1"])

    def test_so_a_equipe_com_a_tela_liberada(self):
        self.assertEqual(pessoa("cliente", TUDO, equipe=False).get("/api/presenca/painel/").status_code, 403)
        self.assertEqual(pessoa("sem", {"exames": ["consulta"]}).get("/api/presenca/painel/").status_code, 403)
        self.assertEqual(pessoa("ok", TUDO).get("/api/presenca/painel/").status_code, 200)

    def test_tela_do_painel_nao_abre_o_relatorio(self):
        cli = pessoa("so_painel", {"presenca_painel": ["consulta"]})
        self.assertEqual(cli.get("/api/presenca/painel/").status_code, 200)
        self.assertEqual(cli.get("/api/presenca/relatorio/").status_code, 403)
        self.assertEqual(cli.get("/api/presenca/opcoes/").status_code, 200)   # as listas servem às duas telas

    def test_relatorio_html(self):
        r = pessoa("a", TUDO).get("/api/presenca/relatorio/?campos=AY1")
        self.assertEqual(r.status_code, 200)
        self.assertIn("Ana Souza", r.content.decode())
        self.assertNotIn("Bia Lima", r.content.decode())

    def test_pdf_precisa_de_exportar_e_nomeia_o_arquivo(self):
        sem_exportar = pessoa("b", {"presenca_relatorio": ["consulta"]})
        self.assertEqual(sem_exportar.get("/api/presenca/relatorio/pdf/?campos=AY1").status_code, 403)
        with mock.patch.object(presenca, "gerar_pdf", return_value=b"%PDF-teste") as gerar:
            r = pessoa("c", TUDO).get("/api/presenca/relatorio/pdf/?campos=AY1&inicio=2027-01-01&fim=2027-01-10")
        self.assertEqual((r.status_code, r.content), (200, b"%PDF-teste"))
        from urllib.parse import unquote
        self.assertIn("Relatório AY1 - 01-01-27 a 10-01-27.pdf", unquote(r["Content-Disposition"]))
        self.assertEqual(len(gerar.call_args.args[0]["registros"]), 1)

    def test_pdf_sem_registros_avisa(self):
        r = pessoa("d", TUDO).get("/api/presenca/relatorio/pdf/?campos=NADA")
        self.assertEqual(r.status_code, 404)

    def test_todos_os_campos_vira_um_zip_com_um_pdf_por_campo(self):
        import io, zipfile
        def falso(lista):
            return [f"pdf de {d['sigla']}".encode() for d in lista]
        with mock.patch.object(presenca, "gerar_pdfs", side_effect=falso):
            r = pessoa("e", TUDO).get("/api/presenca/relatorio/pdf/?todos=1&inicio=2027-01-01&fim=2027-01-31")
        nomes = sorted(zipfile.ZipFile(io.BytesIO(r.content)).namelist())
        self.assertEqual(nomes, ["Relatório AX1 - 01-27.pdf", "Relatório AY1 - 01-27.pdf"])

    def test_filtros_salvos_sao_de_cada_pessoa(self):
        a, b = pessoa("fa", TUDO), pessoa("fb", TUDO)
        self.assertEqual(a.post("/api/presenca/filtros/", {"nome": "AY1 - mensal", "filtros": {"campos": ["AY1"], "busca": "x"}}, format="json").status_code, 201)
        self.assertEqual(a.get("/api/presenca/filtros/").json(), [{"nome": "AY1 - mensal", "filtros": {"campos": ["AY1"]}}])
        self.assertEqual(b.get("/api/presenca/filtros/").json(), [])
        self.assertEqual(b.delete("/api/presenca/filtros/?nome=AY1 - mensal").status_code, 404)
        self.assertEqual(a.delete("/api/presenca/filtros/?nome=AY1 - mensal").status_code, 204)
        self.assertFalse(FiltroPresenca.objects.exists())


class SincronizarTests(TestCase):
    """Botão "Sincronizar dados" do Painel e o comando sincronizar_presenca: a mesma rotina."""

    LINHAS = planilha(["05/01/2027", "Ana Souza", "111.444.777-35", "AY1", "U1", "Prof 1", "NR 1"],
                      ["08/01/2027", "Bia Lima", "222.555.888-46", "AX1", "U2", "Prof 2", "NR 1"])
    PAINEL_E_ALTERACAO = {"presenca_painel": ["consulta", "alteracao"]}

    def test_botao_grava_e_conta_o_que_mudou(self):
        cli = pessoa("sinc", self.PAINEL_E_ALTERACAO)
        with mock.patch.object(presenca, "ler_planilha", return_value=self.LINHAS):
            r = cli.post("/api/presenca/sincronizar/")
        self.assertEqual(r.status_code, 200)
        self.assertEqual((r.data["registros"], r.data["novos"], r.data["removidos"]), (2, 2, 0))
        self.assertEqual(PresencaPlanilha.objects.filter(removido_em__isnull=True).count(), 2)
        execucao = ExecucaoSincronizacao.objects.get()
        self.assertEqual((execucao.status, execucao.novos), ("ok", 2))
        self.assertIsNotNone(execucao.finalizado_em)

    def test_sem_alteracao_na_tela_nao_sincroniza(self):
        with mock.patch.object(presenca, "ler_planilha", return_value=self.LINHAS) as ler:
            r = pessoa("so_consulta", {"presenca_painel": ["consulta"]}).post("/api/presenca/sincronizar/")
            c = pessoa("cliente", self.PAINEL_E_ALTERACAO, equipe=False).post("/api/presenca/sincronizar/")
            o = pessoa("outra_tela", {"presenca_relatorio": ["consulta", "exportar", "alteracao"]}).post("/api/presenca/sincronizar/")
        self.assertEqual((r.status_code, c.status_code, o.status_code), (403, 403, 403))
        ler.assert_not_called()

    def test_o_get_nao_dispara_leitura(self):
        with mock.patch.object(presenca, "ler_planilha") as ler:
            self.assertEqual(pessoa("g", self.PAINEL_E_ALTERACAO).get("/api/presenca/sincronizar/").status_code, 405)
        ler.assert_not_called()

    def test_erro_esperado_vai_para_a_tela_e_para_o_historico(self):
        cli = pessoa("e", self.PAINEL_E_ALTERACAO)
        with mock.patch.object(presenca, "ler_planilha", return_value=[["x"]]):
            r = cli.post("/api/presenca/sincronizar/")
        self.assertEqual(r.status_code, 502)
        self.assertIn("cabeçalho", r.data["erro"])
        self.assertEqual(ExecucaoSincronizacao.objects.get().status, "erro")

    def test_erro_de_rede_nao_vaza_a_url_nem_o_token(self):
        segredo = "https://script.google.com/macros/s/AKfycbSEGREDO/exec?token=TOKEN-SECRETO"
        cli = pessoa("rede", self.PAINEL_E_ALTERACAO)
        with mock.patch.object(presenca, "ler_planilha", side_effect=RuntimeError(f"500 Server Error for url: {segredo}")), \
                self.assertLogs("core.views_presenca", level="ERROR"):
            r = cli.post("/api/presenca/sincronizar/")
        self.assertEqual(r.status_code, 502)
        guardado = ExecucaoSincronizacao.objects.get()
        for texto in (r.content.decode(), guardado.mensagem):
            self.assertNotIn("TOKEN-SECRETO", texto)
            self.assertNotIn("AKfycbSEGREDO", texto)
        self.assertEqual(guardado.status, "erro")

    def test_duas_leituras_ao_mesmo_tempo_nao_se_atropelam(self):
        modulo = Modulo.objects.create(codigo=presenca.CODIGO_DO_MODULO, nome="Presença", chave="-", ativo=True)
        ExecucaoSincronizacao.objects.create(modulo=modulo, iniciado_em=timezone.now())  # rodando agora
        cli = pessoa("dupla", self.PAINEL_E_ALTERACAO)
        with mock.patch.object(presenca, "ler_planilha", return_value=self.LINHAS) as ler:
            r = cli.post("/api/presenca/sincronizar/")
        self.assertEqual(r.status_code, 409)
        ler.assert_not_called()

    def test_rodada_travada_ha_muito_tempo_nao_bloqueia(self):
        modulo = Modulo.objects.create(codigo=presenca.CODIGO_DO_MODULO, nome="Presença", chave="-", ativo=True)
        ExecucaoSincronizacao.objects.create(modulo=modulo, iniciado_em=timezone.now() - timedelta(hours=2))
        with mock.patch.object(presenca, "ler_planilha", return_value=self.LINHAS):
            self.assertEqual(pessoa("velha", self.PAINEL_E_ALTERACAO).post("/api/presenca/sincronizar/").status_code, 200)

    def test_comando_usa_a_mesma_rotina(self):
        from django.core.management import call_command
        saida = io.StringIO()
        with mock.patch.object(presenca, "ler_planilha", return_value=self.LINHAS):
            call_command("sincronizar_presenca", stdout=saida)
        self.assertIn("2 presenças", saida.getvalue())
        self.assertEqual(PresencaPlanilha.objects.count(), 2)


class UniaoTests(TestCase):
    """A célula do campo vem como "UX4 - UNIÃO LESTE EXEMPLO": a sigla é a 1ª palavra e a união vem da tabela GRUPOS_UNIAO."""

    LINHAS = planilha(["05/01/2027", "Ana Souza", "111.444.777-35", "UX4 - UNIÃO LESTE EXEMPLO", "U1", "P1", "NR 1"],
                      ["06/01/2027", "Bia Lima", "222.555.888-46", "AY1 - Associação Sul Paranaense", "U2", "P2", "NR 1"],
                      ["07/01/2027", "Caio Reis", "333.666.999-57", "AX1", "U3", "P3", "NR 1"],
                      ["08/01/2027", "Dora Cruz", "444.777.000-68", "XYZ - Campo Fora da Lista", "U4", "P4", "NR 1"])

    def sincronizar(self):
        with mock.patch.object(presenca, "ler_planilha", return_value=self.LINHAS):
            presenca.sincronizar()

    def test_sigla_e_nome_da_celula(self):
        self.assertEqual(presenca.sigla_do_campo("UX4 - UNIÃO LESTE EXEMPLO"), "UX4")
        self.assertEqual(presenca.sigla_do_campo("ay1"), "AY1")
        self.assertEqual(presenca.sigla_do_campo(""), "")
        self.assertEqual(presenca.nome_do_campo("UX4 - UNIÃO LESTE EXEMPLO"), "União Leste Exemplo")
        self.assertEqual(presenca.nome_do_campo("AX1"), "")
        registros, _ = presenca.converter(self.LINHAS)
        self.assertEqual([r["campo"] for r in registros], ["UX4", "AY1", "AX1", "XYZ"])

    def test_sigla_digitada_errada_e_novo_tempo(self):
        self.assertEqual(presenca.sigla_do_campo("AX6"), "AX5")
        self.assertEqual(presenca.sigla_do_campo("AY2-"), "AY2")
        self.assertEqual(presenca.sigla_do_campo("UX9-EC - Escola"), "UX9-EC")  # hífen no meio fica
        linhas = planilha(["05/01/2027", "Ana", "111.444.777-35", "AX6", "U1", "P1", "NR 1"],
                          ["06/01/2027", "Bia", "222.555.888-46", "AY2-", "U2", "P2", "NR 1"],
                          ["07/01/2027", "Caio", "333.666.999-57", "NOVO", "U3", "P3", "NR 1"])
        CampoInstitucional.objects.create(sigla="AX6")  # cadastro antigo, criado pela sigla errada
        with mock.patch.object(presenca, "ler_planilha", return_value=linhas):
            presenca.sincronizar()
        por_sigla = {c.sigla: c for c in CampoInstitucional.objects.select_related("uniao")}
        self.assertEqual(sorted(por_sigla), ["AX5", "AY2", "NOVO"])
        self.assertEqual(por_sigla["AX5"].uniao.nome, "UX1 - UNIÃO SUL EXEMPLO")
        self.assertEqual(por_sigla["AY2"].uniao, por_sigla["AX5"].uniao)
        self.assertEqual(por_sigla["NOVO"].uniao.nome, "MARCA EXEMPLO")

    def test_cada_campo_nasce_ligado_a_sua_uniao(self):
        self.sincronizar()
        por_sigla = {c.sigla: c for c in CampoInstitucional.objects.select_related("uniao")}
        self.assertEqual(por_sigla["UX4"].uniao.nome, "UX4 - UNIÃO LESTE EXEMPLO")
        self.assertEqual(por_sigla["UX4"].nome, "União Leste Exemplo")
        self.assertEqual(por_sigla["AY1"].uniao.nome, "UX1 - UNIÃO SUL EXEMPLO")
        self.assertEqual(por_sigla["AX1"].uniao, por_sigla["AY1"].uniao)          # mesma união, uma só linha no banco
        self.assertIsNone(por_sigla["XYZ"].uniao)                                  # fora da tabela: sem união
        self.assertEqual(Uniao.objects.count(), 2)

    def test_filtro_por_uniao_e_a_lista_da_tela(self):
        self.sincronizar()
        ux1 = CampoInstitucional.objects.get(sigla="AY1").uniao
        self.assertEqual(sorted(presenca.filtrar({"uniao": ux1.id}).values_list("campo", flat=True)), ["AX1", "AY1"])
        nomes = [u["nome"] for u in presenca.opcoes()["unioes"]]
        self.assertEqual(nomes, ["UX4", "UX1"])   # o filtro mostra só a sigla (ver UNIOES_NO_FILTRO)

    def test_capa_do_relatorio_usa_a_sigla_e_o_nome(self):
        self.sincronizar()
        dados = presenca.dados_do_relatorio({"campos": "UX4"})
        self.assertEqual((dados["sigla"], dados["associacao"]), ("UX4", "União Leste Exemplo"))
        ux1 = presenca.dados_do_relatorio({"campos": "AY1|AX1"})
        self.assertEqual(ux1["sigla"], "UX1")   # vários campos da mesma união: só a sigla, na capa e no nome do arquivo
        self.assertEqual(presenca.nome_do_arquivo(ux1, date(2027, 1, 1), date(2027, 1, 31)), "Relatório UX1 - 01-27.pdf")

    def test_nao_mexe_no_que_a_administracao_ajustou(self):
        nossa = Uniao.objects.create(nome="UX1", nome_busca="ux1")  # união que já existia, com outro nome
        CampoInstitucional.objects.create(sigla="AY1", nome="Nome que a equipe escolheu", emails="resp@ay1.org")
        self.sincronizar()
        ay1 = CampoInstitucional.objects.get(sigla="AY1")
        self.assertEqual((ay1.nome, ay1.emails), ("Nome que a equipe escolheu", "resp@ay1.org"))
        self.assertEqual(ay1.uniao, nossa)                                          # reaproveita a união existente
        self.assertEqual(Uniao.objects.filter(nome_busca="ux1").count(), 1)

    def test_ler_de_novo_nao_duplica(self):
        self.sincronizar()
        self.sincronizar()
        self.assertEqual(CampoInstitucional.objects.count(), 4)
        self.assertEqual(Uniao.objects.count(), 2)


@override_settings(MAILERS=MAILERS, CAIXAS_EMAIL=CAIXAS)
class EmailTests(TestCase):
    def setUp(self):
        CampoInstitucional.objects.create(sigla="AY1", nome="Associação Sul Paranaense", emails="resp@ay1.org")
        carregar(["05/01/2027", "Ana Souza", "111.444.777-35", "AY1", "U1", "Prof 1", "NR 1"],
                 ["08/01/2027", "Bia Lima", "222.555.888-46", "AX1", "U2", "Prof 2", "NR 1"])
        self.envio = {"campo": "AY1", "inicio": "2027-01-01", "fim": "2027-01-10", "remetente": "suporte@central.org",
                      "para": "resp@ay1.org", "copia": "suporte@exemplo.org",
                      "assunto": "Relatório AY1", "corpo": "Segue o relatório."}

    def test_prepara_o_email_padrao_do_campo(self):
        r = pessoa("g", TUDO, email=True).get("/api/presenca/email/?campos=AY1&inicio=2027-01-01&fim=2027-01-10").json()
        self.assertEqual((r["para"], r["anexo"], r["registros"]), ("resp@ay1.org", "Relatório AY1 - 01-01-27 a 10-01-27.pdf", 1))
        self.assertIn("campo AY1", r["corpo"])
        self.assertIn("01/01/2027 a 10/01/2027", r["assunto"])
        self.assertEqual([x["email"] for x in r["remetentes"]][0], "suporte@central.org")

    def test_todos_os_campos_vai_para_jader_com_assistente_em_copia(self):
        r = pessoa("g2", TUDO, email=True).get("/api/presenca/email/?inicio=2027-01-01&fim=2027-01-10").json()
        self.assertEqual((r["campo"], r["para"], r["copia"], r["registros"]),
                         ("TODOS", "responsavel.todos@exemplo.org", "assistente.sst@exemplo.org", 2))
        self.assertIn("todos os campos institucionais", r["corpo"])
        self.assertIn("um arquivo PDF para cada campo", r["corpo"])
        self.assertIn("Todos os campos", r["assunto"])
        self.assertEqual(r["anexo"], "2 PDFs, um para cada campo")

    def test_envia_todos_os_campos_um_pdf_por_campo_no_mesmo_email(self):
        envio = {**self.envio, "campo": "TODOS", "para": "responsavel.todos@exemplo.org",
                 "copia": "assistente.sst@exemplo.org"}
        with mock.patch.object(presenca, "gerar_pdfs", side_effect=lambda lista, *a: [b"%PDF-" + d["sigla"].encode() for d in lista]) as gerar:
            r = pessoa("h2", TUDO, email=True).post("/api/presenca/email/", envio, format="json")
        self.assertEqual(r.status_code, 201)
        por_campo = gerar.call_args.args[0]
        self.assertEqual(sorted(x["nome"] for d in por_campo for x in d["registros"]), ["Ana Souza", "Bia Lima"])
        self.assertEqual(sorted((d["sigla"], len(d["registros"])) for d in por_campo), [("AX1", 1), ("AY1", 1)])   # um arquivo por campo, cada um só com o seu
        [m] = mail.outbox
        self.assertEqual(sorted(a[0] for a in m.attachments), ["Relatório AX1 - 01-01-27 a 10-01-27.pdf", "Relatório AY1 - 01-01-27 a 10-01-27.pdf"])
        self.assertEqual((m.to, m.cc), (["responsavel.todos@exemplo.org"], ["assistente.sst@exemplo.org"]))
        self.assertEqual(EnvioPresenca.objects.get().campo, "TODOS")

    def test_dois_campos_marcados_nao_abrem_o_email(self):
        r = pessoa("g3", TUDO, email=True).get("/api/presenca/email/?campos=AY1|AX1")
        self.assertEqual(r.status_code, 400)

    def test_envia_so_com_os_dados_do_campo_e_registra(self):
        with mock.patch.object(presenca, "gerar_pdf", return_value=b"%PDF-teste") as gerar:
            r = pessoa("h", TUDO, email=True).post("/api/presenca/email/", self.envio, format="json")
        self.assertEqual(r.status_code, 201)
        self.assertEqual([x["nome"] for x in gerar.call_args.args[0]["registros"]], ["Ana Souza"])   # nada de outro campo
        [m] = mail.outbox
        self.assertEqual((m.to, m.cc, m.from_email), (["resp@ay1.org"], ["suporte@exemplo.org"], "suporte@central.org"))
        self.assertEqual(m.attachments[0][0], "Relatório AY1 - 01-01-27 a 10-01-27.pdf")
        envio = EnvioPresenca.objects.get()
        self.assertTrue(envio.sucesso)
        self.assertEqual((envio.campo, envio.registros, envio.enviado_por.username), ("AY1", 1, "h"))

    def test_teste_vai_so_para_o_endereco_de_teste_sem_copia(self):
        with mock.patch.object(presenca, "gerar_pdf", return_value=b"%PDF-teste"):
            pessoa("i", TUDO, email=True).post("/api/presenca/email/", {**self.envio, "teste_para": "eu@x.org"}, format="json")
        [m] = mail.outbox
        self.assertEqual((m.to, m.cc), (["eu@x.org"], []))
        self.assertTrue(EnvioPresenca.objects.get().teste)

    def test_sem_liberacao_de_email_no_cadastro_nao_envia(self):
        r = pessoa("j", TUDO, email=False).post("/api/presenca/email/", self.envio, format="json")
        self.assertEqual(r.status_code, 403)
        self.assertEqual(len(mail.outbox), 0)

    def test_caixa_sem_chave_nao_envia(self):
        r = pessoa("k", TUDO, email=True).post("/api/presenca/email/", {**self.envio, "remetente": "outro@x.org"}, format="json")
        self.assertEqual(r.status_code, 503)

    def test_destinatario_invalido_e_campo_sem_registro(self):
        cli = pessoa("l", TUDO, email=True)
        self.assertEqual(cli.post("/api/presenca/email/", {**self.envio, "para": "isto-nao-e-email"}, format="json").status_code, 400)
        with mock.patch.object(presenca, "gerar_pdf", return_value=b"x"):
            self.assertEqual(cli.post("/api/presenca/email/", {**self.envio, "campo": "ZZZ"}, format="json").status_code, 400)
        self.assertEqual(len(mail.outbox), 0)

    def test_falha_do_envio_fica_registrada(self):
        with mock.patch.object(presenca, "gerar_pdf", side_effect=RuntimeError("Chrome caiu")):
            r = pessoa("m", TUDO, email=True).post("/api/presenca/email/", self.envio, format="json")
        self.assertEqual(r.status_code, 502)
        envio = EnvioPresenca.objects.get()
        self.assertFalse(envio.sucesso)
        self.assertIn("Chrome caiu", envio.erro)


class UnidadesSemTreinamentoTests(TestCase):
    """Gráfico "Unidades sem treinamento": a lista de unidades esperadas contra quem já tem presença com treinamento."""

    LISTA = ["AY1 - COLÉGIO UM", "AY1 - COLÉGIO DOIS", "AY1 - IGREJAS (ORX's: 14)*", "ABC - ESCOLA TRES Não tem Funcionários",
             "ABC - ESCOLA TRES", "COLÉGIO SEM CAMPO"]

    def carregar(self, *linhas):
        registros, _ = presenca.converter([["Base de dados (Suporte)"], CABECALHO, *linhas])
        presenca.gravar(registros, AGORA)

    def setUp(self):
        arquivo = Path(tempfile.mkdtemp()) / "unidades.txt"
        arquivo.write_text("\n".join(self.LISTA), encoding="utf-8")
        patcher = mock.patch.object(presenca, "ARQUIVO_DE_UNIDADES", arquivo)
        patcher.start()
        self.addCleanup(patcher.stop)
        d = "05/01/2027"
        self.carregar(
            [d, "Ana", "", "AY1", "AY1 - Colégio Um", "P1", "NR 5"],          # nome com outra caixa: vale
            [d, "Bia", "", "AY1", "AY1 - COLÉGIO DOIS", "P1", ""],            # presença sem treinamento não conta
            [d, "Caio", "", "ABC", "ABC - ESCOLA TRES", "P1", "NR 6"])

    def test_nome_sem_as_anotacoes_e_repetida_vale_uma_vez(self):
        self.assertEqual(presenca.limpar_nome_da_unidade("AX3 - IGREJAS (ORX's: 46)*"), "AX3 - IGREJAS")
        self.assertEqual(presenca.limpar_nome_da_unidade("AY1 - OGX - VERIFICAR SE AINDA POSSUÍ FUNCIONÁRIOS"), "AY1 - OGX")
        self.assertEqual(presenca.limpar_nome_da_unidade("LOJA EXEMPLO - BOM RETIRO  - (VERIFICAR A EXISTÊNCIA DE FUNCIONÁRIOS)"),
                         "LOJA EXEMPLO - BOM RETIRO")
        self.assertEqual(len(presenca.unidades_esperadas()), 5)    # as duas "ESCOLA TRES" viram uma

    def test_conta_quem_nao_tem_presenca_com_treinamento(self):
        u = presenca.painel({})["unidades_sem_treino"]
        self.assertEqual((u["esperadas"], u["com"], u["sem"]), (5, 2, 3))
        self.assertEqual(sorted(x["nome"] for x in u["lista"]), ["AY1 - COLÉGIO DOIS", "AY1 - IGREJAS", "COLÉGIO SEM CAMPO"])

    def test_agrupa_por_campo_e_deixa_o_sem_campo_por_ultimo(self):
        u = presenca.painel({})["unidades_sem_treino"]
        self.assertEqual([(c["nome"], c["qtd"], c["total"]) for c in u["por_campo"]], [("AY1", 2, 3), ("Sem campo identificado", 1, 1)])

    def test_filtro_de_campo_so_considera_as_unidades_dele(self):
        u = presenca.painel({"campos": ["AY1"]})["unidades_sem_treino"]
        self.assertEqual((u["esperadas"], u["sem"]), (3, 2))   # a sem campo só aparece sem filtro de campo

    def test_a_escolha_de_uma_unidade_nos_graficos_nao_esvazia_a_lista(self):
        u = presenca.painel({"sel_unidade": "AY1 - Colégio Um"})["unidades_sem_treino"]
        self.assertEqual(u["sem"], 3)

    def test_periodo_sem_presenca_deixa_todas_sem_treinamento(self):
        u = presenca.painel({"inicio": "2027-02-01", "fim": "2027-02-28"})["unidades_sem_treino"]
        self.assertEqual((u["com"], u["sem"]), (0, 5))

    def test_sem_arquivo_de_unidades_o_grafico_vem_vazio(self):
        with mock.patch.object(presenca, "ARQUIVO_DE_UNIDADES", Path("/nao/existe.txt")):
            self.assertEqual(presenca.painel({})["unidades_sem_treino"]["esperadas"], 0)


class CampoDaUnidadeNaListaTests(TestCase):
    """O campo de cada unidade da lista: o da lista (1ª coluna), depois o da planilha, depois a sigla que abre o nome."""

    def test_ordem_de_quem_define_o_campo(self):
        arquivo = Path(tempfile.mkdtemp()) / "unidades.txt"
        arquivo.write_text("\n".join([
            "AX7|COLÉGIO EXEMPLO CASCAVEL",                          # a lista diz o campo
            "AY1|AY1 - COLÉGIO UM",                                      # a lista ganha da planilha (que diz UX1)
            "|COLÉGIO EXEMPLO JA VISTO",                              # sem campo na lista: vale o da planilha
            "|REDEX - PX1",                                       # sem campo na lista e na planilha: vale o começo do nome
            "|COLÉGIO SEM CAMPO"]), encoding="utf-8")
        registros, _ = presenca.converter([["Base de dados (Suporte)"], CABECALHO,
                                           ["05/01/2027", "Ana", "", "UX1", "AY1 - Colégio Um", "P1", "NR 5"],
                                           ["05/01/2027", "Bia", "", "AY6", "Colégio Exemplo Ja Visto", "P1", "NR 5"]])
        presenca.gravar(registros, AGORA)
        with mock.patch.object(presenca, "ARQUIVO_DE_UNIDADES", arquivo):
            u = presenca.unidades_sem_treinamento({}, [])
        campo = {x["nome"]: x["campo"] for x in u["lista"]}
        self.assertEqual(campo["COLÉGIO EXEMPLO CASCAVEL"], "AX7")
        self.assertEqual(campo["AY1 - COLÉGIO UM"], "AY1")
        self.assertEqual(campo["COLÉGIO EXEMPLO JA VISTO"], "AY6")
        self.assertEqual(campo["REDEX - PX1"], "REDEX")
        self.assertEqual(campo["COLÉGIO SEM CAMPO"], "Sem campo identificado")

    def test_filtro_de_campo_usa_o_campo_da_lista(self):
        arquivo = Path(tempfile.mkdtemp()) / "unidades.txt"
        arquivo.write_text("AX7|COLÉGIO EXEMPLO CASCAVEL\nAY1|COLÉGIO EXEMPLO PINHAIS\n", encoding="utf-8")
        with mock.patch.object(presenca, "ARQUIVO_DE_UNIDADES", arquivo):
            u = presenca.unidades_sem_treinamento({"campos": ["AX7"]}, [])
        self.assertEqual([x["nome"] for x in u["lista"]], ["COLÉGIO EXEMPLO CASCAVEL"])

    def test_filtro_de_uniao_usa_a_uniao_da_lista(self):
        from core.models import Uniao
        arquivo = Path(tempfile.mkdtemp()) / "unidades.txt"
        arquivo.write_text("\n".join([
            "UX1|AX7|COLÉGIO EXEMPLO CASCAVEL",
            "UX2|AY6|COLÉGIO EXEMPLO CPA",
            "REDEX|HX2|HOSPITAL EXEMPLO MODELO - UNIDADE CENTRO"]), encoding="utf-8")
        ux1 = Uniao.objects.create(nome="UX1 - UNIÃO SUL EXEMPLO", nome_busca="ux1 - uniao sul brasileira")
        ux2 = Uniao.objects.create(nome="UX2 - UNIÃO CENTRO-OESTE EXEMPLO", nome_busca="ux2 - uniao centro-oeste brasileira")
        CampoInstitucional.objects.create(sigla="HX2", uniao=ux2)     # cadastro antigo, com a união errada: a lista manda
        with mock.patch.object(presenca, "ARQUIVO_DE_UNIDADES", arquivo):
            nomes = lambda uniao: [x["nome"] for x in presenca.unidades_sem_treinamento({"uniao": uniao.id}, [])["lista"]]
            self.assertEqual(nomes(ux1), ["COLÉGIO EXEMPLO CASCAVEL"])
            self.assertEqual(nomes(ux2), ["COLÉGIO EXEMPLO CPA"])

    def test_linha_com_tres_colunas(self):
        arquivo = Path(tempfile.mkdtemp()) / "unidades.txt"
        arquivo.write_text("UX1|AX7|COLÉGIO EXEMPLO CASCAVEL\nAY1|AY1 - COLÉGIO UM\nSÓ O NOME\n", encoding="utf-8")
        with mock.patch.object(presenca, "ARQUIVO_DE_UNIDADES", arquivo):
            achadas = {v["nome"]: (v["uniao"], v["sigla"]) for v in presenca.unidades_esperadas().values()}
        self.assertEqual(achadas, {"COLÉGIO EXEMPLO CASCAVEL": ("UX1", "AX7"), "AY1 - COLÉGIO UM": ("", "AY1"), "SÓ O NOME": ("", "")})

    def test_separador_barra_ou_tabulacao(self):
        arquivo = Path(tempfile.mkdtemp()) / "unidades.txt"
        arquivo.write_text("AY1|LOJA EXEMPLO - BOM RETIRO\nCACH\tCOLÉGIO EXEMPLO CACHOEIRINHA\n", encoding="utf-8")
        with mock.patch.object(presenca, "ARQUIVO_DE_UNIDADES", arquivo):
            achadas = {v["nome"]: v["sigla"] for v in presenca.unidades_esperadas().values()}
        self.assertEqual(achadas, {"LOJA EXEMPLO - BOM RETIRO": "AY1", "COLÉGIO EXEMPLO CACHOEIRINHA": "CACH"})

    def test_arquivo_sem_a_coluna_de_sigla_continua_valendo(self):
        arquivo = Path(tempfile.mkdtemp()) / "unidades.txt"
        arquivo.write_text("AY1 - COLÉGIO UM\nCOLÉGIO SEM CAMPO\n", encoding="utf-8")
        with mock.patch.object(presenca, "ARQUIVO_DE_UNIDADES", arquivo):
            self.assertEqual({v["sigla"] for v in presenca.unidades_esperadas().values()}, {""})


class ConferirUnidadesPlanilhaTest(TestCase):
    def test_mostra_o_que_esta_so_na_planilha_e_so_na_lista(self):
        from io import StringIO
        from django.core.management import call_command
        from django.utils import timezone
        agora = timezone.now()
        for i, unidade in enumerate(["UNIDADE FORA DA LISTA", "Colégio  Exemplo Itajaí"]):
            PresencaPlanilha.objects.create(chave=f"k{i}", unidade=unidade, campo="AX9", primeira_leitura=agora, lida_em=agora)
        saida = StringIO()
        with mock.patch.object(presenca, "unidades_esperadas", return_value={
                "COLEGIO EXEMPLO ITAJAI": {"nome": "COLÉGIO EXEMPLO ITAJAÍ", "sigla": "AX9", "uniao": "UX1"},
                "UNIDADE SO NA LISTA": {"nome": "UNIDADE SO NA LISTA", "sigla": "AX1", "uniao": "UX1"}}):
            call_command("conferir_unidades_planilha", stdout=saida)
        texto = saida.getvalue()
        self.assertIn("UNIDADE FORA DA LISTA", texto)
        self.assertIn("UNIDADE SO NA LISTA", texto)
        self.assertEqual(texto.count("ITAJA"), 0)   # a que casa (mesmo com acento e espaço duplo) não aparece


class SemTreinamentoExcelTest(TestCase):
    def setUp(self):
        carregar(["05/01/2027", "Ana Souza", "111.444.777-35", "AY1", "U1", "Prof 1", "NR 1"])
        self.lista = {"U1": {"nome": "U1", "sigla": "AY1", "uniao": "UX1"}, "U2 SEM": {"nome": "U2 SEM", "sigla": "AY1", "uniao": "UX1"},
                      "U3 SEM": {"nome": "U3 SEM", "sigla": "AX1", "uniao": "UX1"}}

    def baixar(self, cli, query=""):
        with mock.patch.object(presenca, "unidades_esperadas", return_value=self.lista):
            return cli.get("/api/presenca/sem-treinamento/excel/" + query)

    def test_excel_traz_so_as_unidades_sem_treinamento_sem_dados_de_pessoa(self):
        import openpyxl
        r = self.baixar(pessoa("x1", {"presenca_painel": ["consulta"]}))
        self.assertEqual(r.status_code, 200)
        self.assertIn("Unidades sem treinamento", r["Content-Disposition"])
        livro = openpyxl.load_workbook(io.BytesIO(r.content))
        self.assertEqual(livro.sheetnames, ["Unidades sem treinamento", "Por campo", "Resumo"])
        linhas = list(livro["Unidades sem treinamento"].iter_rows(values_only=True))
        self.assertEqual(linhas, [("Campo", "Unidade"), ("AX1", "U3 SEM"), ("AY1", "U2 SEM")])
        tudo = " ".join(str(c) for aba in livro for l in aba.iter_rows(values_only=True) for c in l if c is not None)
        self.assertNotIn("Ana Souza", tudo)
        self.assertNotIn("111.444", tudo)

    def test_sem_a_tela_do_painel_nao_baixa(self):
        r = self.baixar(pessoa("x2", {"presenca_relatorio": ["consulta"]}))
        self.assertEqual(r.status_code, 403)

    def test_pdf_do_indicador_usa_o_modelo_e_o_nome_com_o_periodo(self):
        with mock.patch.object(presenca, "gerar_pdf_sem_treinamento", return_value=b"%PDF-teste") as gerar:
            r = self.baixar_pdf(pessoa("x3", {"presenca_painel": ["consulta"]}), "?inicio=2027-01-01&fim=2027-01-31")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r["Content-Type"], "application/pdf")
        self.assertIn("Unidades sem treinamento", r["Content-Disposition"])
        dados = gerar.call_args.args[0]
        self.assertEqual((dados["esperadas"], dados["sem"], dados["periodo"]), (3, 2, "01/01/2027 a 31/01/2027"))
        self.assertEqual([u["nome"] for u in dados["lista"]], ["U3 SEM", "U2 SEM"])

    def test_previa_em_html_do_indicador(self):
        with mock.patch.object(presenca, "unidades_esperadas", return_value=self.lista):
            r = pessoa("x5", {"presenca_painel": ["consulta"]}).get("/api/presenca/sem-treinamento/html/")
            sem_painel = pessoa("x6", {"presenca_relatorio": ["consulta"]}).get("/api/presenca/sem-treinamento/html/")
        self.assertEqual(r.status_code, 200)
        self.assertIn("U3 SEM", r.content.decode())
        self.assertNotIn("__LOGO__", r.content.decode())
        self.assertEqual(sem_painel.status_code, 403)

    def test_modelo_traz_os_dois_titulos_da_capa(self):
        modelo = presenca.MODELO_SEM_TREINAMENTO.read_text(encoding="utf-8")
        self.assertIn("Campos sem presença registrada em treinamentos", modelo)
        self.assertIn("Unidades sem presença registrada em treinamentos", modelo)

    def test_pdf_sem_a_tela_do_painel_nao_baixa(self):
        self.assertEqual(self.baixar_pdf(pessoa("x4", {"presenca_relatorio": ["consulta"]})).status_code, 403)

    def test_html_do_modelo_leva_as_fontes_e_o_logo_do_relatorio_de_presenca(self):
        html = presenca.renderizar_html_sem_treinamento({"esperadas": 1, "com": 0, "sem": 1, "pct": 100, "por_campo": [], "lista": []})
        self.assertNotIn("__FONTES__", html)
        self.assertNotIn("__LOGO__", html)
        self.assertIn("@font-face", html)
        self.assertIn("data:image/png;base64", html)

    def baixar_pdf(self, cli, query=""):
        with mock.patch.object(presenca, "unidades_esperadas", return_value=self.lista):
            return cli.get("/api/presenca/sem-treinamento/pdf/" + query)
