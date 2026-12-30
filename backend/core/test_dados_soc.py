"""Linha completa do SOC em `dados_soc` (decisão de 11/12/2026): só para consulta, sem mudar as telas."""
from datetime import date, datetime, timedelta
from datetime import timezone as tz
from io import StringIO
from unittest import mock

from django.core.management import CommandError, call_command
from django.db.migrations.recorder import MigrationRecorder
from django.test import TestCase

from core.fotos import gravar_foto
from core.models import (Atestado, AtestadoRecebido, ExameDaFicha, ExecucaoSincronizacao, Ficha, Foto, Modulo)
from core.registros import FONTES, gravar, juntar_chamadas, linha_completa

AGORA = datetime(2026, 12, 11, 5, tzinfo=tz.utc)
DEPOIS = AGORA + timedelta(days=1)


class LinhaCompletaTests(TestCase):

    def test_exame_guarda_resultado_e_ficha_nao_repete(self):
        linha = {"EMPRESA": "1", "SEQUENCIAFICHA": "100", "CODFUNCIONARIO": "7", "DATAFICHA": "10/12/2026",
                 "TIPOFICHA": "2", "SEQUENCIARESULTADOEXAME": "1", "CODEXAME": "1", "NOMEEXAME": "Clínico",
                 "DATAEXAME": "10/12/2026", "RESULTADOEXAME": "Normal", "NOMEFUNCIONARIO": "Fulana"}
        gravar(FONTES["exames"], [linha], "", date(2026, 12, 1), date(2026, 12, 31), AGORA)
        exame = ExameDaFicha.objects.get()
        self.assertEqual(exame.dados_soc["RESULTADOEXAME"], "Normal")
        self.assertEqual(exame.dados_soc["NOMEFUNCIONARIO"], "Fulana")
        self.assertEqual(Ficha.objects.get().dados_soc, {})

    def test_atestado_guarda_cid_e_atualiza_na_releitura(self):
        linha = {"CODIGO_SEQUENCIAL_ATESTADO": "55", "CODIGO_FUNCIONARIO": "7", "DT_FICHA_ATESTADO": "05/12/2026",
                 "CID": "J11", "NOME": "Fulana"}
        fonte = FONTES["atestados"]
        gravar(fonte, [linha], "1", date(2026, 12, 1), date(2026, 12, 31), AGORA)
        gravar(fonte, [{**linha, "CID": "J10"}], "1", date(2026, 12, 1), date(2026, 12, 31), DEPOIS)
        atestado = Atestado.objects.get()
        self.assertEqual(atestado.dados_soc["CID"], "J10")
        self.assertEqual(atestado.primeira_vez_visto, AGORA)

    def test_campos_internos_e_valores_estranhos(self):
        linhas = juntar_chamadas([{"CODIGOFUNCIONARIO": "7", "NOMETURMA": "T", "DATALISTA": "01/12/2026", "PRESENTE": "sim"}])
        self.assertNotIn("_CHAMADAS", linha_completa(linhas[0]))
        self.assertEqual(linha_completa({"A": date(2026, 1, 2), "B": None, "C": 3})["A"], "2026-01-02")

    def test_convocacao_guarda_a_linha_inteira(self):
        from core.convocacao import converter
        campos = converter({"CODIGOEMPRESA": "1", "CODIGOFUNCIONARIO": "7", "CODIGOEXAME": "X",
                            "CPFFUNCIONARIO": "123", "TELEFONE": "4199"}, {})
        self.assertEqual(campos["dados_soc"]["CPFFUNCIONARIO"], "123")

    def test_atestado_do_robo_guarda_a_linha_da_planilha(self):
        from core.robo.gravacao import gravar_atestados
        reg = {"funcionario_hash": "h", "data_envio": date(2026, 12, 1), "unidade_nome": "U", "setor_nome": "S",
               "cargo_nome": "C", "status": "Pendentes", "analisado": False, "data_ultima_movimentacao": None,
               "dados_soc": {"nome do funcionario": "Fulana", "descricao da mensagem": "Ilegível"}}
        gravar_atestados("1", [reg], AGORA)
        self.assertEqual(AtestadoRecebido.objects.get().dados_soc["nome do funcionario"], "Fulana")


class FotoCompletaTests(TestCase):

    def setUp(self):
        self.modulo = Modulo.objects.create(nome="Funcionários", codigo="193228", chave="x")

    def gravar(self, registros, agora):
        return gravar_foto(self.modulo, "1", registros, lambda r: r["CODIGO"], ["CODIGO", "SITUACAO"], agora)

    def test_mudanca_so_no_registro_completo_nao_cria_versao(self):
        self.gravar([{"CODIGO": "1", "SITUACAO": "Ativo", "CPF": "123", "TELEFONE": "1"}], AGORA)
        self.assertEqual(self.gravar([{"CODIGO": "1", "SITUACAO": "Ativo", "CPF": "123", "TELEFONE": "2"}], DEPOIS),
                         (0, 0, 0))
        foto = Foto.objects.get()
        self.assertEqual(foto.dados, {"CODIGO": "1", "SITUACAO": "Ativo"})
        self.assertEqual(foto.dados_soc["TELEFONE"], "2")
        self.assertEqual(foto.visto_ate, DEPOIS)

    def test_mudanca_nos_campos_da_tela_cria_versao_com_registro_completo(self):
        self.gravar([{"CODIGO": "1", "SITUACAO": "Ativo", "CPF": "123"}], AGORA)
        self.assertEqual(self.gravar([{"CODIGO": "1", "SITUACAO": "Inativo", "CPF": "123", "_chave": "x"}], DEPOIS),
                         (0, 1, 0))
        nova = Foto.objects.get(substituido_em__isnull=True)
        self.assertEqual(nova.dados_soc, {"CODIGO": "1", "SITUACAO": "Inativo", "CPF": "123"})


class RelerHistoricoTests(TestCase):

    def setUp(self):
        self.modulo = Modulo.objects.create(nome="Atestados", codigo="220505", chave="x")
        self.migracao = MigrationRecorder.Migration.objects.get(app="core", name="0048_dados_completos_do_soc")

    def janela(self, inicio):
        return ExecucaoSincronizacao.objects.create(
            modulo=self.modulo, empresa_codigo="1", janela_inicio=date(2026, 1, 1), janela_fim=date(2026, 1, 31),
            iniciado_em=inicio, finalizado_em=inicio, status="ok")

    def rodar(self, *opcoes):
        with mock.patch("core.management.commands.sincronizar_registros.SocCliente") as cliente, \
                mock.patch("core.management.commands.sincronizar_registros.time.sleep"), \
                mock.patch("core.management.commands.sincronizar_registros.timezone.localdate", return_value=date(2026, 2, 1)):
            cliente.return_value.consultar.return_value = []
            call_command("sincronizar_registros", "--fonte", "atestados", "--empresa", "1", *opcoes, stdout=StringIO())
            return cliente.return_value.consultar.call_count

    def test_reler_precisa_de_desde(self):
        with self.assertRaises(CommandError):
            self.rodar("--reler")

    def test_sem_reler_janela_concluida_e_pulada(self):
        self.janela(self.migracao.applied - timedelta(days=30))
        chamadas_sem = self.rodar("--desde", "01/01/2026")
        chamadas_com = self.rodar("--desde", "01/01/2026", "--reler")
        # Hoje = 01/02: a janela de fevereiro (até hoje) é sempre lida; a de janeiro já tinha sido concluída
        self.assertEqual((chamadas_sem, chamadas_com), (1, 2))
        # Janeiro foi relido agora (depois da migração): rodar de novo continua de onde parou
        self.assertEqual(self.rodar("--desde", "01/01/2026", "--reler"), 1)
