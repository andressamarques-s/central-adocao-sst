"""Agenda de treinamentos: situação de cada chamada, confirmar, reagendar e comprovante."""
import shutil
import tempfile
from datetime import timedelta

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings

from .adocao import hoje
from .models import (ComprovanteTreinamento, DispensaTreinamento, PrevisaoTreinamento, RegistroAcesso, RegistroTreinamento,
                     Treinamento, Unidade)
from .test_homologacao import API, Base

URL = API + "agenda/"
PROVAS = API + "comprovantes/"
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 20


def um_print(nome="chamada.png", conteudo=PNG):
    return SimpleUploadedFile(nome, conteudo, content_type="image/png")


class AgendaTests(Base):
    def setUp(self):
        super().setUp()
        pasta = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, pasta, True)
        ajuste = override_settings(ANEXOS_DIR=pasta)
        ajuste.enable()
        self.addCleanup(ajuste.disable)
        Unidade.objects.create(empresa_codigo="1", codigo="11", nome="Escola Exemplo", nome_busca="ESCOLA EXEMPLO")
        self.outro = Treinamento.objects.exclude(pk=self.treinamento.pk).first()
        self.data = hoje() + timedelta(days=10)

    def marcar(self, **dados):
        corpo = {"empresa": "1", "unidades": ["10", "11"], "treinamentos": [self.treinamento.pk, self.outro.pk],
                 "data": str(self.data), "instrutor": "Marina", **dados}
        resposta = self.suporte.post(API + "previsoes/", corpo, format="json")
        self.assertEqual(resposta.status_code, 201, resposta.content)
        return resposta

    def agenda(self, data=None):
        return self.suporte.get(URL, {"mes": (data or self.data).strftime("%Y-%m")}).json()

    def linha(self, data=None):
        dados = self.agenda(data)
        linhas = dados["marcados"] + dados["realizados"]
        self.assertEqual(len(linhas), 1, linhas)
        return linhas[0]

    def reagendar(self, ids, **dados):
        corpo = {"previsoes": ids, "data": str(self.data), "instrutor": "Marina", **dados}
        return self.suporte.post(URL + "reagendar/", corpo, format="json")

    def anexar(self, registros, arquivo=None):
        return self.suporte.post(PROVAS, {"registros": ",".join(map(str, registros)), "arquivo": arquivo or um_print()},
                                 format="multipart")

    def test_uma_chamada_e_uma_linha_com_as_unidades_e_os_treinamentos(self):
        self.marcar(horario="14:30")
        linha = self.linha()
        self.assertEqual((linha["situacao"], linha["horario"], linha["instrutor"]), ("previsto", "14:30", "Marina"))
        self.assertEqual((len(linha["unidades"]), len(linha["treinamentos"]), len(linha["previsoes"])), (2, 2, 4))

    def test_confirmar_vira_agendado_e_da_para_desfazer(self):
        self.marcar()
        ids = self.linha()["previsoes"]
        for confirmar, situacao in ((True, "agendado"), (False, "previsto")):
            resposta = self.suporte.post(URL + "confirmar/", {"previsoes": ids, "confirmar": confirmar}, format="json")
            self.assertEqual(resposta.status_code, 204)
            self.assertEqual(self.linha()["situacao"], situacao)

    def test_reagendar_volta_para_previsto_e_guarda_a_anterior(self):
        self.marcar(confirmada=True, horario="09:00")
        nova = self.data + timedelta(days=1)
        self.assertEqual(self.reagendar(self.linha()["previsoes"], data=str(nova), horario="09:00").status_code, 204)
        self.assertEqual(self.linha(nova)["situacao"], "previsto")
        self.assertEqual(PrevisaoTreinamento.objects.filter(cancelado_em__isnull=False).count(), 4)

    def test_reagendar_ja_confirmado_fica_agendado(self):
        self.marcar()
        nova = self.data + timedelta(days=1)
        self.reagendar(self.linha()["previsoes"], data=str(nova), confirmada=True)
        self.assertEqual(self.linha(nova)["situacao"], "agendado")

    def test_mudar_o_horario_e_reagendar_mas_informar_o_primeiro_horario_nao(self):
        self.marcar(confirmada=True)
        self.marcar(horario="10:00")
        self.assertEqual(self.linha()["situacao"], "agendado")
        self.marcar()  # o formulário sem horário não apaga o que estava marcado
        self.assertEqual(self.linha()["horario"], "10:00")
        self.marcar(horario="11:00")
        self.assertEqual(self.linha()["situacao"], "previsto")

    def test_trocar_so_quem_realiza_mantem_a_confirmacao(self):
        self.marcar(confirmada=True)
        self.marcar(instrutor="Caio")
        self.assertEqual((self.linha()["situacao"], self.linha()["instrutor"]), ("agendado", "Caio"))

    def test_data_vencida_fica_atrasada_e_continua_prevista_ou_agendada(self):
        self.marcar(confirmada=True)
        PrevisaoTreinamento.objects.update(data=hoje() - timedelta(days=1), ano=hoje().year)
        linha = self.linha()
        self.assertEqual((linha["situacao"], linha["atrasado"]), ("agendado", True))

    def test_marcados_de_qualquer_mes_vem_junto_para_a_busca(self):
        self.marcar()
        outro_mes = hoje().replace(day=1) - timedelta(days=1)
        self.assertEqual(len(self.agenda(outro_mes)["marcados"]), 1)

    def test_agendar_so_parte_da_chamada(self):
        self.marcar()
        itens = self.linha()["itens"]
        so_uma = [i["id"] for i in itens if i["unidade"] == "Sede Exemplo"]
        self.assertEqual(self.reagendar(so_uma, confirmada=True, horario="08:00").status_code, 204)
        linhas = self.agenda()["marcados"]
        self.assertEqual(sorted((l["situacao"], l["horario"], len(l["itens"])) for l in linhas),
                         [("agendado", "08:00", 2), ("previsto", "", 2)])

    def test_registra_a_chamada_com_varios_treinamentos_por_unidade(self):
        DispensaTreinamento.objects.create(empresa_codigo="1", unidade_codigo="10", treinamento=self.outro)
        corpo = {"empresa": "1", "data": str(hoje()), "instrutor": "Marina", "tipo": "novo", "unidades": [
            {"unidade": "10", "participantes": ["Ana"], "treinamentos": [self.treinamento.pk]},
            {"unidade": "11", "participantes": ["Caio"], "treinamentos": [self.treinamento.pk, self.outro.pk]}]}
        resposta = self.suporte.post(API + "registrar/", corpo, format="json")
        self.assertEqual((resposta.status_code, len(resposta.json()["ids"])), (201, 3))
        # o "não se aplica" da unidade que não registrou aquele treinamento continua valendo
        self.assertFalse(resposta.json()["desfez_nao_se_aplica"])
        corpo["unidades"][0]["treinamentos"] = []
        self.assertEqual(self.suporte.post(API + "registrar/", corpo, format="json").status_code, 400)
        self.assertEqual(RegistroTreinamento.objects.count(), 3)

    def test_o_horario_fica_no_treinamento_realizado(self):
        self.marcar(data=str(hoje()), horario="15:00")
        self.registrar(data=str(hoje()))  # sem horário: vale o da previsão
        self.registrar(data=str(hoje()), treinamento=self.outro.pk, horario="16:30")
        self.assertEqual(sorted(l["horario"] for l in self.agenda(hoje())["realizados"]), ["15:00", "16:30"])
        self.assertEqual(self.registrar(data=str(hoje()), horario="25:00").status_code, 400)

    def test_confirmar_e_reagendar_recusam_tela_velha_e_data_passada(self):
        self.marcar()
        ids = self.linha()["previsoes"]
        self.assertEqual(self.reagendar(ids, data=str(hoje() - timedelta(days=1))).status_code, 400)
        self.assertEqual(self.reagendar(ids + [99999]).status_code, 400)
        self.assertEqual(self.suporte.post(URL + "confirmar/", {"previsoes": []}, format="json").status_code, 400)

    def test_realizado_sem_comprovante_e_um_print_vale_para_a_chamada_toda(self):
        self.registrar(data=str(hoje()))
        self.registrar(data=str(hoje()), treinamento=self.outro.pk)
        linha = self.linha(hoje())
        self.assertEqual((linha["situacao"], linha["sem_comprovante"], len(linha["registros"])), ("realizado", True, 2))
        self.assertEqual(self.anexar(linha["registros"]).status_code, 201)
        linha = self.linha(hoje())
        self.assertEqual((linha["sem_comprovante"], len(linha["comprovantes"])), (False, 1))
        consulta = self.suporte.get(API + "treinamentos/").json()
        self.assertEqual([len(r["comprovantes"]) for r in consulta], [1, 1])

    def test_so_aceita_imagem_ou_pdf_de_verdade(self):
        registro = self.registrar(data=str(hoje())).json()["id"]
        for arquivo in (um_print("a.exe"), um_print("a.png", b"<html>"), um_print("a.pdf", PNG)):
            self.assertEqual(self.anexar([registro], arquivo).status_code, 400, arquivo.name)
        self.assertEqual(ComprovanteTreinamento.objects.count(), 0)
        self.assertEqual(self.anexar([registro], um_print("a.pdf", b"%PDF-1.7 x")).status_code, 201)

    def test_baixar_registra_o_acesso_e_retirar_guarda_quem_retirou(self):
        registro = self.registrar(data=str(hoje())).json()["id"]
        comprovante = self.anexar([registro]).json()["id"]
        resposta = self.suporte.get(PROVAS + f"{comprovante}/")
        self.assertEqual(resposta.status_code, 200)
        self.assertEqual(b"".join(resposta.streaming_content), PNG)
        self.assertIn("attachment", resposta["Content-Disposition"])
        self.assertTrue(RegistroAcesso.objects.filter(acao=RegistroAcesso.EXPORTOU, usuario="marina").exists())
        self.assertEqual(self.suporte.post(PROVAS + f"{comprovante}/retirar/").status_code, 204)
        self.assertEqual(self.suporte.get(PROVAS + f"{comprovante}/").status_code, 404)
        self.assertEqual(ComprovanteTreinamento.objects.get().cancelado_por.username, "marina")
        self.assertTrue(self.linha(hoje())["sem_comprovante"])

    def test_registro_cancelado_nao_deixa_o_comprovante_acessivel(self):
        registro = self.registrar(data=str(hoje())).json()["id"]
        comprovante = self.anexar([registro]).json()["id"]
        self.suporte.delete(API + f"treinamentos/{registro}/")
        self.assertEqual(self.suporte.get(PROVAS + f"{comprovante}/").status_code, 404)
        self.assertEqual(self.anexar([registro]).status_code, 400)
        self.assertEqual(RegistroTreinamento.objects.get().comprovantes.count(), 1)
