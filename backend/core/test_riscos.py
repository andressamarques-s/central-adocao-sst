"""Cargos com risco por unidade (Exporta Dados 226291): leitura, gravação e o passo "Riscos incluídos nos GHEs" da ficha."""
from io import BytesIO, StringIO
from unittest.mock import patch

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase
from django.utils import timezone
from openpyxl import load_workbook

from core.achados import achados_da_unidade, riscos_da_unidade
from core.frentes import frentes_da_unidade
from core.management.commands.sincronizar_riscos import gravar_cobertura, resumir_por_unidade
from core.models import CoberturaRisco, Empresa, Modulo, Unidade
from core.soc_cliente import SocErro
from core.models import RegistroAcesso
from core.test_homologacao import cliente, pessoa
from core.test_robo_controle import PastaTemporaria
from core.models import CoberturaRisco, Empresa, Foto, Modulo, Unidade

COMANDO = "core.management.commands.sincronizar_riscos"
ROTINA = "core.management.commands.sincronizar_tudo"
PASSO = ("carga", "riscos_ghe")


def linha(unidade="10", setor="Docência", cargo="Professor", risco="Sim", ghe="Sim", **extras):
    return {"CODIGO_UNIDADE": unidade, "NOME_UNIDADE": f"Unidade {unidade}", "NOME_SETOR": setor, "NOME_CARGO": cargo,
            "POSSUI_RISCO": risco, "USA_GHE": ghe, "ATIVO_UNIDADE": "Sim", "ATIVO_SETOR": "Sim", "ATIVO_CARGO": "Sim",
            "ATIVO_HIERAQUIA": "Sim", "CODIGO_SETOR": f"S-{setor}", "CODIGO_CARGO": f"C-{cargo}", **extras}


class ResumoTests(TestCase):
    def test_conta_cargos_ativos_com_e_sem_risco_por_unidade(self):
        resumo = resumir_por_unidade([
            linha(cargo="Professor"), linha(cargo="Secretária", risco="Não"), linha(cargo="Zelador", risco="Não", setor="Apoio"),
            linha(unidade="20", cargo="Diretor")])
        self.assertEqual((resumo["10"]["ativos"], resumo["10"]["com_risco"], resumo["10"]["usa_ghe"]), (3, 1, True))
        self.assertEqual(resumo["10"]["sem_risco"], [{"setor": "Docência", "cargo": "Secretária", "setor_codigo": "S-Docência", "cargo_codigo": "C-Secretária"},
                                                      {"setor": "Apoio", "cargo": "Zelador", "setor_codigo": "S-Apoio", "cargo_codigo": "C-Zelador"}])
        self.assertEqual((resumo["20"]["ativos"], resumo["20"]["com_risco"], resumo["20"]["sem_risco"]), (1, 1, []))

    def test_cargo_setor_ou_unidade_inativos_nao_contam(self):
        resumo = resumir_por_unidade([
            linha(cargo="Professor"), linha(cargo="Antigo", risco="Não", ATIVO_CARGO="Não"),
            linha(setor="Extinto", risco="Não", ATIVO_SETOR="Não"), linha(unidade="30", ATIVO_UNIDADE="Não")])
        self.assertEqual((resumo["10"]["ativos"], resumo["10"]["sem_risco"]), (1, []))
        self.assertNotIn("30", resumo)

    def test_coluna_ausente_nao_descarta_a_linha(self):
        sem_colunas = {k: v for k, v in linha().items() if not k.startswith("ATIVO_")}
        self.assertEqual(resumir_por_unidade([sem_colunas])["10"]["ativos"], 1)

    def test_resumo_nao_leva_dado_de_pessoa(self):
        resumo = resumir_por_unidade([linha(NOME_FUNCIONARIO="Fulana", CPF="000")])
        self.assertNotIn("Fulana", str(resumo))


class TelaDeRiscosTests(TestCase):
    def setUp(self):
        Empresa.objects.create(codigo="1", nome="ESCOLA MODELO")
        Unidade.objects.create(empresa_codigo="1", codigo="10", nome="Sede", nome_busca="SEDE")
        gravar_cobertura("1", resumir_por_unidade([
            linha(cargo="Professor"), linha(cargo="Eletricista", setor="Manutenção", risco="Não", ghe="Não")]), timezone.now())

    def test_mostra_ghe_risco_e_os_cargos_sem_risco(self):
        dados = cliente(pessoa("rita", {"riscos": ["consulta"]})).get("/api/riscos/").json()
        [l] = dados["linhas"]
        self.assertEqual((l["empresa"], l["cargos"], l["com_risco"]), ("ESCOLA MODELO", 2, 1))
        self.assertEqual((l["usa_ghe"], l["ghes"]), (True, None))
        self.assertEqual(l["sem_risco"], [{"setor": "Manutenção", "cargo": "Eletricista", "setor_codigo": "S-Manutenção",
                                           "cargo_codigo": "C-Eletricista", "funcionarios": None}])
        self.assertIsNotNone(dados["lido_em"])

    def test_conta_os_funcionarios_nao_inativos_do_cargo_sem_risco(self):
        modulo = Modulo.objects.create(nome="Funcionários", codigo="193228", chave="x")
        agora = timezone.now()
        for codigo, sit in (("1", "Ativo"), ("2", "Férias"), ("3", "Inativo")):
            Foto.objects.create(modulo=modulo, empresa_codigo="1", chave=codigo, hash=codigo, visto_desde=agora, visto_ate=agora,
                                dados={"CODIGO": codigo, "CODIGOUNIDADE": "10", "CODIGOSETOR": "S-Manutenção",
                                       "CODIGOCARGO": "C-Eletricista", "SITUACAO": sit})
        [l] = cliente(pessoa("nina", {"riscos": ["consulta"]})).get("/api/riscos/").json()["linhas"]
        self.assertEqual(l["sem_risco"][0]["funcionarios"], 2)


    def test_excel_so_leva_nomes_para_quem_pode_exportar(self):
        modulo = Modulo.objects.create(nome="Funcionários", codigo="193228", chave="x")
        agora = timezone.now()
        for codigo, nome, sit in (("1", "=Ana Teste", "Ativo"), ("2", "Beto Teste", "Inativo")):
            Foto.objects.create(modulo=modulo, empresa_codigo="1", chave=codigo, hash=codigo, visto_desde=agora, visto_ate=agora,
                                dados={"CODIGO": codigo, "NOME": nome, "CODIGOUNIDADE": "10", "CODIGOSETOR": "S-Manutenção",
                                       "CODIGOCARGO": "C-Eletricista", "SITUACAO": sit})

        def baixar(usuario, acoes):
            resposta = cliente(pessoa(usuario, {"riscos": acoes})).post("/api/riscos/planilha/", {"unidades": "1/10"})
            self.assertEqual(resposta.status_code, 200)
            aba = load_workbook(BytesIO(resposta.content))["Cargos sem risco"]
            return [[c.value for c in linha] for linha in aba.iter_rows(min_row=2)], aba

        linhas, _ = baixar("caio", ["consulta"])
        self.assertEqual(linhas, [["Instituição", "Unidade", "Setor", "Cargo sem risco", "Pessoas no cargo"],
                                  ["ESCOLA MODELO", "Sede", "Manutenção", "Eletricista", 1]])
        linhas, aba = baixar("dora", ["consulta", "exportar"])
        self.assertEqual(linhas[1:], [["ESCOLA MODELO", "Sede", "Manutenção", "Eletricista", "=Ana Teste"]])
        self.assertEqual(aba["E3"].data_type, "s")  # não vira fórmula
        self.assertTrue(RegistroAcesso.objects.filter(usuario="dora", acao=RegistroAcesso.EXPORTOU).exists())

    def test_sem_a_tela_de_riscos_nao_ve_nem_com_a_ficha(self):
        so_ficha = cliente(pessoa("leo", {"ficha_unidade": ["consulta", "inclusao", "exclusao"]}))
        self.assertEqual(so_ficha.get("/api/riscos/").status_code, 403)
        self.assertEqual(so_ficha.post("/api/riscos/planilha/", {"unidades": "1/10"}).status_code, 403)


class GravacaoTests(TestCase):
    def test_troca_a_cobertura_da_empresa_e_tira_unidade_que_sumiu(self):
        agora = timezone.now()
        gravar_cobertura("1", resumir_por_unidade([linha(unidade="10"), linha(unidade="20", risco="Não")]), agora)
        gravar_cobertura("2", resumir_por_unidade([linha(unidade="10")]), agora)
        gravar_cobertura("1", resumir_por_unidade([linha(unidade="10", cargo="A"), linha(unidade="10", cargo="B")]), agora)
        self.assertEqual(sorted(CoberturaRisco.objects.filter(empresa_codigo="1").values_list("unidade_codigo", "cargos_ativos")),
                         [("10", 2)])
        self.assertEqual(CoberturaRisco.objects.filter(empresa_codigo="2").count(), 1)  # a outra empresa não mexe


class ComandoTests(PastaTemporaria, TestCase):
    def setUp(self):
        super().setUp()
        Empresa.objects.create(codigo="1", nome="A")
        Empresa.objects.create(codigo="2", nome="B")
        Empresa.objects.create(codigo="3", nome="C", ativo=False)
        self.modulo = Modulo.objects.create(nome="Hierarquia por riscos", codigo="226291", chave="x", campo_filtro_empresa="empresaTrabalho")

    def rodar(self, respostas, ghes=None):
        chamadas, self.chamadas_ghe = [], []

        def buscar(modulo, empresa_alvo=None, parametros_extras=None, **_):
            if modulo.codigo == "207666":
                self.chamadas_ghe.append(parametros_extras)
                resposta = ghes[parametros_extras["empresa"]]
                if isinstance(resposta, Exception):
                    raise resposta
                return resposta
            chamadas.append((empresa_alvo, parametros_extras))
            resposta = respostas[empresa_alvo]
            if isinstance(resposta, Exception):
                raise resposta
            return resposta

        saida = StringIO()
        with patch(f"{COMANDO}.SocCliente") as cliente:
            cliente.return_value.buscar_dados.side_effect = buscar
            if any(isinstance(r, Exception) for r in [*respostas.values(), *(ghes or {}).values()]):
                with self.assertRaisesMessage(CommandError, "com erro"):
                    call_command("sincronizar_riscos", "--pausa", "0", stdout=saida, stderr=saida)
                return chamadas, saida.getvalue()
            call_command("sincronizar_riscos", "--pausa", "0", stdout=saida, stderr=saida)
        return chamadas, saida.getvalue()

    def test_le_so_empresas_ativas_uma_de_cada_vez_com_filtros_de_ativos(self):
        chamadas, saida = self.rodar({"1": [linha()], "2": []})
        self.assertEqual([c[0] for c in chamadas], ["1", "2"])
        self.assertEqual(chamadas[0][1], {"statusUnidade": "1", "statusHierarquia": "1", "statusSetor": "1", "statusCargo": "1"})
        self.assertEqual(CoberturaRisco.objects.count(), 1)
        self.assertIn("1 unidades em 2 empresas (1 sem hierarquia ativa, 0 com erro)", saida)

    def test_erro_numa_empresa_nao_para_as_outras_nem_apaga_o_que_ja_tinha(self):
        gravar_cobertura("1", resumir_por_unidade([linha()]), timezone.now())
        _, saida = self.rodar({"1": SocErro("Empresa de trabalho não cadastrada"), "2": [linha(unidade="50")]})
        self.assertEqual(sorted(CoberturaRisco.objects.values_list("empresa_codigo", "unidade_codigo")), [("1", "10"), ("2", "50")])
        self.assertIn("1 com erro", saida)

    def modulo_ghe(self):
        Modulo.objects.create(nome="GHE", codigo="207666", chave="y")

    def test_conta_os_ghes_ativos_so_das_empresas_que_usam_ghe(self):
        self.modulo_ghe()
        _, saida = self.rodar({"1": [linha()], "2": [linha(unidade="50", ghe="Não")]},
                              ghes={"1": [{"codigoGhe": "7"}, {"codigoGhe": "7"}, {"codigoGhe": "8"}]})
        self.assertEqual(self.chamadas_ghe, [{"empresa": "1", "situacaoghe": "ativo"}])
        self.assertEqual(dict(CoberturaRisco.objects.values_list("empresa_codigo", "ghes_ativos")), {"1": 2, "2": None})
        self.assertIn("contados em 1 empresas", saida)

    def test_erro_no_ghe_grava_os_riscos_e_guarda_o_numero_anterior(self):
        self.modulo_ghe()
        gravar_cobertura("1", resumir_por_unidade([linha()]), timezone.now(), 5)
        self.rodar({"1": [linha(), linha(cargo="B", risco="Não")], "2": []}, ghes={"1": SocErro("sem acesso")})
        c = CoberturaRisco.objects.get(empresa_codigo="1")
        self.assertEqual((c.cargos_ativos, c.cargos_com_risco, c.ghes_ativos), (2, 1, 5))

    def test_sem_o_modulo_de_ghe_os_riscos_sao_lidos_do_mesmo_jeito(self):
        _, saida = self.rodar({"1": [linha()], "2": []})
        self.assertEqual(self.chamadas_ghe, [])
        self.assertIn("GHE não lido", saida)

    def test_sem_modulo_ou_com_filtro_errado_avisa_o_que_fazer(self):
        self.modulo.campo_filtro_empresa = ""
        self.modulo.save()
        with self.assertRaisesMessage(CommandError, "empresaTrabalho"):
            call_command("sincronizar_riscos", stdout=StringIO())
        self.modulo.delete()
        with self.assertRaisesMessage(CommandError, "não está cadastrado"):
            call_command("sincronizar_riscos", stdout=StringIO())


class FichaTests(TestCase):
    def cobertura(self, ativos, com_risco, sem_risco=()):
        CoberturaRisco.objects.create(empresa_codigo="1", unidade_codigo="10", unidade_nome="Sede", cargos_ativos=ativos,
                                      cargos_com_risco=com_risco, sem_risco=list(sem_risco), lido_em=timezone.now())

    def test_todos_os_cargos_com_risco_sugere_o_passo(self):
        self.cobertura(300, 300)
        achado = achados_da_unidade("1", "10")[PASSO]
        self.assertEqual(achado["origem"], "soc")
        self.assertIn("300 de 300 cargos com risco", achado["texto"])

    def test_com_cargo_sem_risco_mostra_o_numero_mas_nao_sugere(self):
        self.cobertura(300, 294, [{"setor": "Apoio", "cargo": "Zelador"}])
        self.assertNotIn(PASSO, achados_da_unidade("1", "10"))
        riscos = riscos_da_unidade("1", "10")
        self.assertEqual((riscos["cargos"], riscos["com_risco"], riscos["sem_risco"]), (300, 294, [{"setor": "Apoio", "cargo": "Zelador"}]))

    def test_sem_leitura_ou_sem_cargos_nao_mostra_nada(self):
        self.assertIsNone(riscos_da_unidade("1", "10"))
        self.cobertura(0, 0)
        self.assertIsNone(riscos_da_unidade("1", "10"))
        self.assertNotIn(PASSO, achados_da_unidade("1", "10"))

    def test_carga_inicial_traz_os_numeros_e_so_ela(self):
        self.cobertura(10, 9, [{"setor": "S", "cargo": "C"}])
        frentes = {f["chave"]: f for f in frentes_da_unidade("1", "10", {"modulos": []})}
        self.assertEqual(frentes["carga"]["riscos"]["com_risco"], 9)
        self.assertNotIn("riscos", frentes["questionario"])


class RotinaTests(PastaTemporaria, TestCase):
    def rodar(self, *argumentos):
        with patch(f"{ROTINA}.call_command") as chamada:
            call_command("sincronizar_tudo", *argumentos, stdout=StringIO())
        return {c.args[0] for c in chamada.call_args_list}

    def test_riscos_entram_na_rotina_diaria_mas_nao_nas_rodadas_extras(self):
        self.assertIn("sincronizar_riscos", self.rodar("--sem-robo"))
        self.assertNotIn("sincronizar_riscos", self.rodar("--so-requisicoes"))
        self.assertNotIn("sincronizar_riscos", self.rodar("--sem-robo", "--sem-riscos"))
