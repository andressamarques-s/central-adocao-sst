import tempfile
import time
from datetime import timedelta
from io import StringIO
from pathlib import Path
from unittest.mock import MagicMock, patch

from django.conf import settings
from django.contrib.auth.models import User
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase, TestCase, override_settings
from django.utils import timezone

from core.models import ExecucaoSincronizacao, Modulo, PerfilAcesso
from core.robo import controle
from core.robo.navegador import Aba, CaptchaNecessario, RoboErro
from core.robo.telas import reabrir_se_caiu
from core.trava import trava

ROBO = "core.management.commands.robo_soc"
ROTINA = "core.management.commands.sincronizar_tudo"
CONTAGEM = "core.management.commands.sincronizar_contagem"


class PastaTemporaria:
    """Os marcadores e travas ficam em BASE_DIR/logs: cada teste usa uma pasta própria."""

    def setUp(self):
        super().setUp()
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        troca = override_settings(BASE_DIR=Path(pasta.name))
        troca.enable()
        self.addCleanup(troca.disable)


class TravaTests(PastaTemporaria, SimpleTestCase):
    def test_a_segunda_rodada_nao_pega_a_trava(self):
        with trava("robo") as primeira, trava("robo") as segunda, trava("rotina") as outra:
            self.assertEqual((primeira, segunda, outra), (True, False, True))
        with trava("robo") as depois:
            self.assertTrue(depois)


class CaptchaTests(PastaTemporaria, SimpleTestCase):
    def test_marca_guarda_o_que_faltou_e_some_ao_limpar(self):
        self.assertIsNone(controle.captcha_pendente())
        controle.marcar_captcha(["vacinacao"])
        self.assertEqual(controle.captcha_pendente()["relatorios"], ["vacinacao"])
        controle.limpar_captcha()
        self.assertIsNone(controle.captcha_pendente())

    def test_marca_de_outro_dia_nao_vale(self):
        with patch("django.utils.timezone.now", return_value=timezone.now() - timedelta(days=1)):
            controle.marcar_captcha(["estoque"])
        self.assertIsNone(controle.captcha_pendente())


class VigiaTests(SimpleTestCase):
    def test_limite_padrao_e_de_quinze_minutos(self):
        self.assertEqual(controle.LIMITE_SEM_SINAL, 15 * 60)

    def test_age_quando_para_de_haver_sinal_e_nao_age_andando(self):
        chamadas = []
        with controle.Vigia(lambda: chamadas.append(1), limite=0.3, intervalo=0.05):
            for _ in range(8):
                controle.sinal()
                time.sleep(0.1)
            self.assertEqual(chamadas, [])
            time.sleep(0.5)
        self.assertTrue(chamadas)


class ReinicioTests(SimpleTestCase):
    def aba(self, *paginas):
        with patch("core.robo.navegador.conectar", return_value=paginas[0]):
            return Aba(playwright=MagicMock())

    def test_pagina_que_responde_continua_a_mesma(self):
        pagina = MagicMock()
        aba = self.aba(pagina)
        self.assertIs(reabrir_se_caiu(aba), aba)
        self.assertEqual(aba.reinicios, 0)

    def test_pagina_caida_abre_outra_aba_no_mesmo_chrome_sem_entrar_de_novo(self):
        caida, outra_aba = MagicMock(), MagicMock()
        caida.locator.return_value.get_attribute.side_effect = RuntimeError("Target crashed")
        caida.context.new_page.return_value = outra_aba
        aba = self.aba(caida)
        with patch("core.robo.navegador.abrir_chrome") as abrir, patch("core.robo.navegador.fechar_chrome_do_robo") as fechar, \
                patch("core.robo.telas.garantir_sessao") as sessao, patch("core.robo.telas.fazer_login") as login:
            reabrir_se_caiu(aba)
        self.assertIs(aba.pagina, outra_aba)
        self.assertEqual(aba.reinicios, 0)
        abrir.assert_not_called()
        fechar.assert_not_called()
        login.assert_not_called()
        sessao.assert_called_once_with(aba)  # só confere a sessão; entra de novo apenas se ela tiver caído

    def test_se_a_aba_nova_tambem_cai_troca_o_chrome_e_entra_de_novo(self):
        caida, nova = MagicMock(), MagicMock()
        caida.locator.return_value.get_attribute.side_effect = RuntimeError("Target crashed")
        caida.context.new_page.side_effect = RuntimeError("Browser closed")
        aba = self.aba(caida)
        with patch("core.robo.navegador.conectar", return_value=nova), patch("core.robo.navegador.abrir_chrome"), \
                patch("core.robo.navegador.fechar_chrome_do_robo") as fechar, patch("core.robo.telas.fazer_login") as login:
            reabrir_se_caiu(aba)
        self.assertIs(aba.pagina, nova)
        self.assertEqual(aba.reinicios, 1)
        fechar.assert_called_once()
        login.assert_called_once_with(aba)

    def test_captcha_na_aba_nova_para_tudo_sem_reiniciar_o_chrome(self):
        caida, outra_aba = MagicMock(), MagicMock()
        caida.locator.return_value.get_attribute.side_effect = RuntimeError("Target crashed")
        caida.context.new_page.return_value = outra_aba
        aba = self.aba(caida)
        with patch("core.robo.navegador.fechar_chrome_do_robo") as fechar, \
                patch("core.robo.telas.garantir_sessao", side_effect=CaptchaNecessario("captcha")):
            with self.assertRaises(CaptchaNecessario):
                reabrir_se_caiu(aba)
        fechar.assert_not_called()

    def test_para_de_insistir_depois_do_limite(self):
        aba = self.aba(MagicMock())
        aba.reinicios = Aba.MAXIMO_DE_REINICIOS
        with self.assertRaises(RoboErro):
            aba.reiniciar()


class RoboTests(PastaTemporaria, SimpleTestCase):
    """O comando inteiro, com o Chrome e o SOC trocados por dublês."""

    def rodar(self, *argumentos, chrome=False, logado=True, login=None, relatorios=()):
        saida = StringIO()
        self.lidos = []
        dubles = {f"rodar_{nome}": (lambda nome: lambda _s, _p, _o: self.lidos.append(nome))(nome)
                  for nome in ("atestados", "estoque", "movimentacao", "vacinacao", "questionarios")}
        for nome, erro in relatorios:
            dubles[f"rodar_{nome}"] = MagicMock(side_effect=erro)
        with patch(f"{ROBO}.chrome_aberto", return_value=chrome), patch(f"{ROBO}.abrir_chrome"), \
                patch(f"{ROBO}.fechar_chrome_do_robo") as fechar, patch(f"{ROBO}.sync_playwright"), patch(f"{ROBO}.Aba"), \
                patch(f"{ROBO}.ja_logado", return_value=logado), patch(f"{ROBO}.fazer_login", side_effect=login) as entrar, \
                patch(f"{ROBO}.reabrir_se_caiu"), patch.multiple(f"{ROBO}.Command", **dubles), \
                patch.dict("os.environ"):
            try:
                call_command("robo_soc", *argumentos, stdout=saida, stderr=saida)
            finally:
                self.fechou, self.entrou = fechar.called, entrar.called
        return saida.getvalue()

    def test_sem_captcha_pendente_a_conferencia_nao_faz_nada(self):
        self.assertEqual(self.rodar("--se-esperando-captcha"), "")
        self.assertFalse(self.entrou)

    def test_captcha_ainda_na_tela_nao_mexe_no_chrome(self):
        controle.marcar_captcha(["questionarios"])
        saida = self.rodar("--se-esperando-captcha", chrome=True, logado=False)
        self.assertIn("ainda esperando", saida)
        self.assertEqual((self.entrou, self.fechou, self.lidos), (False, False, []))
        self.assertIsNotNone(controle.captcha_pendente())

    def test_rodada_normal_tambem_respeita_o_captcha_na_tela(self):
        controle.marcar_captcha(["questionarios"])
        self.rodar(chrome=True, logado=False)
        self.assertFalse(self.entrou)

    def test_depois_de_resolvido_le_so_o_que_faltou(self):
        controle.marcar_captcha(["vacinacao", "questionarios"])
        self.rodar("--se-esperando-captcha", chrome=True, logado=True)
        self.assertEqual(self.lidos, ["vacinacao", "questionarios"])
        self.assertTrue(self.fechou)
        self.assertIsNone(controle.captcha_pendente())

    def test_captcha_no_login_marca_tudo_e_deixa_o_chrome_aberto(self):
        with self.assertRaises(CommandError):
            self.rodar(login=CaptchaNecessario("imagem"))
        self.assertFalse(self.fechou)
        self.assertEqual(len(controle.captcha_pendente()["relatorios"]), 5)

    def test_captcha_no_meio_marca_dali_em_diante(self):
        with self.assertRaises(CommandError):
            self.rodar(relatorios=[("movimentacao", CaptchaNecessario("imagem"))])
        self.assertEqual(self.lidos, ["atestados", "estoque"])
        self.assertEqual(controle.captcha_pendente()["relatorios"], ["movimentacao", "vacinacao", "questionarios"])

    def test_nao_comeca_com_outro_robo_rodando(self):
        with trava("robo"):
            saida = self.rodar()
        self.assertIn("Já há um robô rodando", saida)
        self.assertFalse(self.entrou)


class RodadaExtraTests(PastaTemporaria, TestCase):
    def rodar(self, *argumentos):
        with patch(f"{ROTINA}.call_command") as chamada:
            saida = StringIO()
            call_command("sincronizar_tudo", *argumentos, stdout=saida)
        return {c.args[0]: c.args[1:] for c in chamada.call_args_list}, saida.getvalue()

    def test_so_requisicoes_sem_robo_nem_semanais_nem_revisao_de_sexta(self):
        with patch(f"{ROTINA}.timezone.localdate", return_value=timezone.datetime(2026, 12, 11).date()):  # sexta
            chamadas, _ = self.rodar("--so-requisicoes")
        self.assertEqual(set(chamadas), {"sincronizar_fotos", "sincronizar_prestadores", "sincronizar_registros",
                                         "sincronizar_incompany"})
        self.assertEqual(chamadas["sincronizar_registros"], ("--dias", "7"))

    def test_sexta_revisao_de_90_dias_com_exames_de_12_meses(self):
        with patch(f"{ROTINA}.timezone.localdate", return_value=timezone.datetime(2026, 12, 11).date()):  # sexta
            chamadas, _ = self.rodar("--sem-robo")
        self.assertEqual(chamadas["sincronizar_registros"], ("--dias", "90", "--revisao"))

    def test_com_outra_rodando_nao_comeca_nem_marca_o_dia(self):
        with trava("rotina"):
            chamadas, saida = self.rodar("--uma-vez-por-dia")
        self.assertEqual(chamadas, {})
        self.assertIn("já há uma rotina rodando", saida)
        self.assertFalse((settings.BASE_DIR / "logs" / "ultima_rotina.txt").exists())
        chamadas, _ = self.rodar("--uma-vez-por-dia")
        self.assertIn("robo_soc", chamadas)

    def rodar_com_falhas(self, *falhas, captcha=False):
        def chamar(comando, *_, **__):
            if comando in falhas:
                raise CommandError("SOC fora do ar")

        with patch(f"{ROTINA}.call_command", side_effect=chamar) as chamada, \
                patch(f"{ROTINA}.captcha_pendente", return_value={"desde": "05:10"} if captcha else None):
            call_command("sincronizar_tudo", "--uma-vez-por-dia", stdout=StringIO(), stderr=StringIO())
        return [c.args[0] for c in chamada.call_args_list]

    def test_tentativa_seguinte_refaz_so_o_que_falhou(self):
        self.assertGreater(len(self.rodar_com_falhas("sincronizar_fotos")), 1)
        self.assertEqual(self.rodar_com_falhas(), ["sincronizar_fotos"])
        self.assertEqual(self.rodar_com_falhas(), [])  # concluída: não roda de novo no dia

    def test_etapa_que_sempre_falha_para_na_terceira_tentativa(self):
        for _ in range(3):
            self.assertIn("sincronizar_fotos", self.rodar_com_falhas("sincronizar_fotos"))
        self.assertEqual(self.rodar_com_falhas("sincronizar_fotos"), [])

    def test_robo_parado_no_captcha_nao_e_insistido_pela_rotina(self):
        self.assertIn("robo_soc", self.rodar_com_falhas("robo_soc", captcha=True))
        self.assertEqual(self.rodar_com_falhas(captcha=True), [])

    def test_robo_que_caiu_por_outro_motivo_tenta_de_novo(self):
        self.rodar_com_falhas("robo_soc")
        self.assertEqual(self.rodar_com_falhas(), ["robo_soc"])

    def test_leitura_com_erro_registrado_tambem_repete_a_etapa(self):
        modulo = Modulo.objects.create(nome="Fotos", codigo="1", chave="x")

        def chamar(comando, *_, **__):
            if comando == "sincronizar_fotos":
                ExecucaoSincronizacao.objects.create(modulo=modulo, status="erro", iniciado_em=timezone.now())

        with patch(f"{ROTINA}.call_command", side_effect=chamar), patch(f"{ROTINA}.captcha_pendente", return_value=None):
            call_command("sincronizar_tudo", "--uma-vez-por-dia", stdout=StringIO())
        self.assertEqual(self.rodar_com_falhas(), ["sincronizar_fotos"])

    def test_marcador_antigo_so_com_a_data_conta_como_dia_feito(self):
        pasta = settings.BASE_DIR / "logs"
        pasta.mkdir(exist_ok=True)
        (pasta / "ultima_rotina.txt").write_text(timezone.localdate().isoformat())
        self.assertEqual(self.rodar_com_falhas(), [])


class ContagemMensalTests(PastaTemporaria, SimpleTestCase):
    def rodar(self, completa):
        with patch(f"{CONTAGEM}.Command.contar", return_value=completa) as contar:
            call_command("sincronizar_contagem", "--uma-vez-no-mes", stdout=StringIO())
        return contar.called

    def test_repete_ate_terminar_sem_erro_e_depois_para(self):
        self.assertTrue(self.rodar(completa=False))
        self.assertTrue(self.rodar(completa=True))
        self.assertFalse(self.rodar(completa=True))


class AvisoDoCaptchaTests(PastaTemporaria, TestCase):
    def pedir(self, **perfil):
        usuario = User.objects.create_user(f"pessoa{User.objects.count()}", password="Senha-certa-123")
        if perfil:
            PerfilAcesso.objects.create(usuario=usuario, **perfil)
        self.client.force_login(usuario)
        return self.client.get("/api/atualizacao/").json()["captcha"]

    def test_so_a_equipe_ve(self):
        controle.marcar_captcha(["estoque"])
        self.assertIsNotNone(self.pedir(todas_empresas=True))
        self.assertIsNone(self.pedir(todas_empresas=False))


class SessaoTests(TestCase):
    def test_o_login_termina_ao_fechar_o_navegador_e_em_um_dia(self):
        User.objects.create_user("ana", password="Senha-certa-123")
        resposta = self.client.post("/api/login/", {"usuario": "ana", "senha": "Senha-certa-123"},
                                    content_type="application/json")
        self.assertEqual(resposta.status_code, 200)
        self.assertEqual(resposta.cookies["sessionid"]["max-age"], "")  # cookie some ao fechar o navegador
        self.assertTrue(self.client.session.get_expire_at_browser_close())
        self.assertEqual(self.client.session.get_expiry_age(), 24 * 60 * 60)
