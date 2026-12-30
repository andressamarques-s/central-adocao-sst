"""Avisos de atraso (core/atualizacao.py)."""
import os
import shutil
import tempfile
import time
from datetime import timedelta
from pathlib import Path

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from core.atualizacao import avisos, copia_atrasada
from core.copia_seguranca import ARQUIVOS, BANCO
from core.models import AtendimentoInCompany, ExecucaoSincronizacao, Modulo, PerfilAcesso
from core.acesso import CHAVES as _TELAS, SOB_LIBERACAO as _SOB

TELAS_ANTIGAS = [t for t in _TELAS if t not in _SOB]  # o que um cadastro antigo via


class AvisoAtualizacaoTests(TestCase):
    def setUp(self):
        self.agora = timezone.now()
        self.robo = Modulo.objects.create(nome="Robô - Atestados", codigo="robo-1239", chave="x")
        self.estoque = Modulo.objects.create(nome="Robô - Estoque", codigo="robo-1066", chave="x")
        self.diario = Modulo.objects.create(nome="Funcionários", codigo="193228", chave="x")

    def rodada(self, modulo, horas_atras, status="ok"):
        quando = self.agora - timedelta(hours=horas_atras)
        ExecucaoSincronizacao.objects.create(modulo=modulo, iniciado_em=quando, finalizado_em=quando, status=status)
        return quando

    def origens(self):
        return [a["origem"] for a in avisos(self.agora)]

    def test_sem_nenhuma_rodada_nao_avisa(self):
        self.assertEqual(self.origens(), [])

    def test_rodada_de_hoje_que_atrasou_algumas_horas_nao_avisa(self):
        self.rodada(self.diario, 29)
        self.rodada(self.robo, 25)
        self.assertEqual(self.origens(), [])

    def test_dia_sem_rodada_avisa_cada_origem(self):
        self.rodada(self.diario, 31)
        self.rodada(self.robo, 31)
        self.assertEqual(self.origens(), ["Robô", "Sincronização diária do SOC"])

    def test_vale_a_ultima_rodada_de_cada_modulo(self):
        self.rodada(self.diario, 80)
        self.rodada(self.diario, 2)
        self.assertEqual(self.origens(), [])

    def test_um_modulo_parado_avisa_com_a_data_dele(self):
        parado = self.rodada(self.robo, 50)
        self.rodada(self.estoque, 2)
        self.assertEqual(avisos(self.agora), [{"origem": "Robô", "ultima": parado}])

    def test_rodada_com_erro_nao_conta(self):
        self.rodada(self.diario, 50)
        self.rodada(self.diario, 1, status="erro")
        self.assertEqual(self.origens(), ["Sincronização diária do SOC"])

    def test_modulo_desativado_nao_conta(self):
        self.rodada(self.robo, 500)
        self.rodada(self.estoque, 2)
        self.robo.ativo = False
        self.robo.save()
        self.assertEqual(self.origens(), [])

    def test_modulo_fora_da_lista_nao_conta(self):
        outro = Modulo.objects.create(nome="Outro", codigo="999999", chave="x")
        self.rodada(outro, 1000)
        self.assertEqual(self.origens(), [])

    def test_semanais_so_avisam_depois_de_oito_dias(self):
        convocacao = Modulo.objects.create(nome="Convocação", codigo="221202", chave="x")
        usuarios = Modulo.objects.create(nome="Usuários", codigo="208599", chave="x")
        self.rodada(convocacao, 7 * 24)
        self.rodada(usuarios, 7 * 24)
        self.assertEqual(self.origens(), [])
        ExecucaoSincronizacao.objects.all().delete()
        self.rodada(convocacao, 9 * 24)
        self.rodada(usuarios, 9 * 24, status="erro")  # erro em alguns usuários: a leitura conta
        self.assertEqual(self.origens(), ["Convocação de exames", "Usuários do SOC"])

    def test_convocacao_completa_sem_nenhuma_empresa_lida_avisa(self):
        convocacao = Modulo.objects.create(nome="Convocação", codigo="221202", chave="x")
        antiga = self.agora - timedelta(days=9)
        ExecucaoSincronizacao.objects.create(modulo=convocacao, empresa_codigo="1", iniciado_em=antiga, finalizado_em=antiga)
        self.rodada(convocacao, 1)  # a rodada completa terminou, mas as empresas falharam
        self.assertEqual(self.origens(), ["Convocação de exames"])

    def atendimento(self, dias_atras, **campos):
        hoje = timezone.localtime(self.agora).date()
        a = AtendimentoInCompany.objects.create(empresa_codigo="1", unidade_codigo="1", unidade_nome="U",
                                                data=hoje - timedelta(days=dias_atras), prestador_nome="P", **campos)
        AtendimentoInCompany.objects.filter(pk=a.pk).update(criado_em=self.agora - timedelta(days=30))
        return a

    def test_in_company_com_leitura_vencida(self):
        self.atendimento(1)                              # ontem: a rotina ainda está no prazo
        self.atendimento(9, sincronizacoes=2)            # já teve as duas leituras
        self.atendimento(9, cancelado_em=self.agora)
        self.assertEqual(self.origens(), [])
        self.atendimento(9, sincronizacoes=1)
        self.assertEqual(avisos(self.agora), [{"origem": "Exames in company", "ultima": None,
                                               "detalhe": "1 atendimento(s) sem a leitura do SOC"}])

    def test_in_company_recem_cadastrado_nao_avisa(self):
        a = self.atendimento(9)
        AtendimentoInCompany.objects.filter(pk=a.pk).update(criado_em=self.agora)
        self.assertEqual(self.origens(), [])


class CopiaAtrasadaTests(TestCase):
    def setUp(self):
        self.base = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.base, ignore_errors=True)
        ajuste = override_settings(BASE_DIR=self.base)
        ajuste.enable()
        self.addCleanup(ajuste.disable)
        self.pasta = self.base / "dados" / "copia_de_seguranca"

    def guardar(self, dias_atras):
        self.pasta.mkdir(parents=True, exist_ok=True)
        quando = time.time() - dias_atras * 86400
        for nome in (BANCO, ARQUIVOS):
            (self.pasta / nome).write_bytes(b"x")
            os.utime(self.pasta / nome, (quando, quando))

    def test_sem_a_pasta_nao_avisa(self):
        self.assertIsNone(copia_atrasada())

    def test_avisa_quando_passa_de_sete_dias_ou_falta_a_copia(self):
        self.pasta.mkdir(parents=True)
        self.assertEqual(copia_atrasada(), {"ultima": None})  # tentou copiar e não conseguiu
        self.guardar(7)
        self.assertIsNone(copia_atrasada())
        self.guardar(8)
        self.assertIsNotNone(copia_atrasada()["ultima"])

    def test_so_o_superusuario_ve(self):
        self.guardar(20)
        equipe = User.objects.create_user("equipe", password="x")
        PerfilAcesso.objects.create(usuario=equipe, todas_empresas=True, telas=TELAS_ANTIGAS)
        for usuario, ve in ((User.objects.create_superuser("adm", password="x"), True), (equipe, False)):
            cliente = APIClient()
            cliente.force_authenticate(usuario)
            self.assertEqual(cliente.get("/api/atualizacao/").json()["copia"] is not None, ve)


class ApiAtualizacaoTests(TestCase):
    def setUp(self):
        modulo = Modulo.objects.create(nome="Funcionários", codigo="193228", chave="x")
        quando = timezone.now() - timedelta(days=3)
        ExecucaoSincronizacao.objects.create(modulo=modulo, iniciado_em=quando, finalizado_em=quando, status="ok")

    def avisos_de(self, usuario):
        cliente = APIClient()
        cliente.force_authenticate(usuario)
        return cliente.get("/api/atualizacao/").json()["avisos"]

    def test_equipe_ve_o_aviso(self):
        self.assertEqual(len(self.avisos_de(User.objects.create_superuser("adm", password="x"))), 1)

    def test_cliente_nao_ve_o_aviso(self):
        usuario = User.objects.create_user("cliente", password="x")
        PerfilAcesso.objects.create(usuario=usuario, telas=TELAS_ANTIGAS)
        self.assertEqual(self.avisos_de(usuario), [])
