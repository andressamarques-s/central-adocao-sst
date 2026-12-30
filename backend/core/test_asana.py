"""Agenda ligada ao Asana. Nada aqui sai para a internet: os pedidos são interceptados."""
import shutil
import tempfile
from datetime import timedelta
from unittest import mock

import requests
from django.conf import settings
from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings

from . import asana_cliente
from .adocao import hoje
from .models import CartaoAsana, DispensaTreinamento, PessoaAsana, PrevisaoTreinamento, RegistroTreinamento, Treinamento, Unidade
from .test_homologacao import API, Base, cliente, pessoa

AGENDA = API + "agenda/"


class AsanaFalso:
    """Guarda o que a Central pediu. `falha` faz todos os pedidos darem errado; `sumido` responde 404 ao atualizar."""

    def __init__(self):
        self.pedidos, self.falha, self.sumido, self.criados, self.enviados = [], False, False, 0, 0

    def _responder(self, metodo, url, dados):
        caminho = url.split("/1.0/")[1]
        if self.falha:
            raise requests.ConnectionError("fora do ar")
        self.pedidos.append((metodo, caminho, dados))
        resposta = mock.Mock(status_code=200)
        if metodo == "put" and self.sumido:
            self.sumido = False
            erro = requests.HTTPError("404", response=mock.Mock(status_code=404))
            resposta.raise_for_status.side_effect = erro
        if metodo == "post" and caminho == "tasks":
            self.criados += 1
            resposta.json.return_value = {"data": {"gid": f"c{self.criados}"}}
        return resposta

    def post(self, url, headers=None, json=None, timeout=None, data=None, files=None):
        if files:
            nome, arquivo, tipo = files["file"]
            resposta = self._responder("post", url, {**data, "nome": nome, "tipo": tipo, "bytes": len(arquivo.read())})
            self.enviados += 1
            resposta.json.return_value = {"data": {"gid": f"a{self.enviados}"}}
            return resposta
        return self._responder("post", url, json["data"])

    def delete(self, url, headers=None, timeout=None):
        return self._responder("delete", url, None)

    def put(self, url, headers=None, json=None, timeout=None):
        return self._responder("put", url, json["data"])

    def de(self, metodo, final):
        return [d for m, c, d in self.pedidos if m == metodo and c.endswith(final)]

    def coluna(self):
        return self.de("post", "addProject")[-1]["section"]


LIGADO = dict(ASANA_TOKEN="token-de-teste", ID_PROJETO_ASANA="proj", ID_COLUNA_AGENDADOS="agendados",
              ID_COLUNA_REAGENDAR="reagendar", ID_COLUNA_FINALIZADO="finalizado")


@override_settings(**LIGADO)
class AsanaNaAgendaTests(Base):
    def setUp(self):
        super().setUp()
        self.asana = AsanaFalso()
        pasta = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, pasta, True)
        ajuste = override_settings(ANEXOS_DIR=pasta)
        ajuste.enable()
        self.addCleanup(ajuste.disable)
        for metodo in ("post", "put", "delete"):
            remendo = mock.patch.object(asana_cliente.requests, metodo, getattr(self.asana, metodo))
            remendo.start()
            self.addCleanup(remendo.stop)
        Unidade.objects.create(empresa_codigo="1", codigo="11", nome="Escola Exemplo", nome_busca="ESCOLA EXEMPLO")
        self.outro = Treinamento.objects.exclude(pk=self.treinamento.pk).first()
        self.data = hoje() + timedelta(days=10)
        marina = User.objects.get(username="marina")
        PessoaAsana.objects.create(usuario=marina, email="marina@exemplo.com", projeto="atividades-marina")

    def marcar(self, **dados):
        corpo = {"empresa": "1", "unidades": ["10", "11"], "treinamentos": [self.treinamento.pk],
                 "data": str(self.data), "instrutor": "Marina", "confirmada": True, **dados}
        resposta = self.suporte.post(API + "previsoes/", corpo, format="json")
        self.assertEqual(resposta.status_code, 201, resposta.content)

    def linhas(self, data=None):
        dados = self.suporte.get(AGENDA, {"mes": (data or self.data).strftime("%Y-%m")}).json()
        return dados["marcados"] + dados["realizados"]

    def reagendar(self, ids, data, **dados):
        corpo = {"previsoes": ids, "data": str(data), "instrutor": "Marina", **dados}
        resposta = self.suporte.post(AGENDA + "reagendar/", corpo, format="json")
        self.assertEqual(resposta.status_code, 204, resposta.content)

    def registrar(self, unidades):
        resposta = self.suporte.post(API + "registrar/", {
            "empresa": "1", "data": str(hoje()), "instrutor": "Marina", "tipo": "novo",
            "unidades": [{"unidade": u, "participantes": ["Pessoa Um"]} for u in unidades],
            "treinamento": self.treinamento.pk}, format="json")
        self.assertEqual(resposta.status_code, 201, resposta.content)
        return resposta.json()["ids"]

    def test_so_o_agendado_vira_um_cartao_por_chamada(self):
        self.marcar(confirmada=False)
        self.assertEqual((self.asana.pedidos, CartaoAsana.objects.count()), ([], 0))
        self.assertIsNone(self.linhas()[0]["asana"])

        self.marcar(horario="14:30", treinamentos=[self.treinamento.pk, self.outro.pk])
        [cartao] = self.asana.de("post", "tasks")
        self.assertNotIn("Marina", cartao["name"])
        self.assertIn("Quem realiza: Marina", cartao["notes"])
        self.assertIn(self.outro.nome, cartao["name"])
        self.assertIn("Escola Exemplo", cartao["notes"])
        self.assertEqual(cartao["due_at"], f"{self.data}T14:30:00-03:00")
        self.assertNotIn("due_on", cartao)
        self.assertEqual((cartao["assignee"], cartao["projects"]), ("marina@exemplo.com", ["proj", "atividades-marina"]))
        self.assertEqual(self.asana.coluna(), "agendados")
        linha = self.linhas()[0]
        self.assertEqual((linha["asana"]["falta"], linha["asana"]["url"]), (False, "https://app.asana.com/0/0/c1"))

    def test_reagendar_usa_o_mesmo_cartao_e_muda_de_coluna(self):
        self.marcar()
        nova = self.data + timedelta(days=1)
        self.reagendar(self.linhas()[0]["previsoes"], nova)
        self.assertEqual((self.asana.de("put", "c1")[-1]["due_on"], self.asana.coluna()), (str(nova), "reagendar"))
        ids = self.linhas(nova)[0]["previsoes"]
        self.suporte.post(AGENDA + "confirmar/", {"previsoes": ids, "confirmar": True}, format="json")
        self.assertEqual((self.asana.coluna(), self.asana.criados, CartaoAsana.objects.count()), ("agendados", 1, 1))

        self.suporte.post(AGENDA + "confirmar/", {"previsoes": ids, "confirmar": False}, format="json")
        self.assertEqual(self.asana.coluna(), "reagendar")

    def test_reagendar_so_uma_parte_deixa_o_cartao_com_o_que_ficou(self):
        self.marcar()
        parte = list(PrevisaoTreinamento.objects.filter(unidade_codigo="11").values_list("id", flat=True))
        self.reagendar(parte, self.data + timedelta(days=1), confirmada=True)
        self.assertEqual(self.asana.criados, 2)
        self.assertNotIn("Escola Exemplo", self.asana.de("put", "c1")[-1]["notes"])
        self.assertIn("Escola Exemplo", self.asana.de("post", "tasks")[-1]["notes"])

    def test_o_que_e_marcado_depois_para_a_mesma_visita_entra_no_mesmo_cartao(self):
        self.marcar(unidades=["10"])
        self.marcar(unidades=["11"])
        self.assertEqual(self.asana.criados, 1)
        self.assertIn("Escola Exemplo", self.asana.de("put", "c1")[-1]["notes"])

    def test_registrar_finaliza_e_apagar_o_registro_volta_para_agendados(self):
        self.data = hoje()
        self.marcar()
        ids = self.registrar(["10", "11"])
        self.assertEqual((self.asana.coluna(), self.asana.de("put", "c1")[-1]["completed"]), ("finalizado", True))
        linha = next(l for l in self.linhas() if l["situacao"] == "realizado")
        self.assertEqual(linha["asana"]["url"], "https://app.asana.com/0/0/c1")

        self.assertEqual(self.suporte.delete(f"{API}treinamentos/{ids[0]}/").status_code, 204)
        self.assertEqual((self.asana.coluna(), self.asana.de("put", "c1")[-1]["completed"]), ("agendados", False))

    def test_asana_fora_do_ar_nao_impede_o_agendamento_e_da_para_reenviar(self):
        self.asana.falha = True
        self.marcar()
        self.assertEqual(PrevisaoTreinamento.objects.count(), 2)
        estado = self.linhas()[0]["asana"]
        self.assertTrue(estado["falta"])
        self.assertIn("Asana", estado["erro"])

        resposta = self.suporte.post(AGENDA + "asana/", {"cartao": estado["cartao"]}, format="json")
        self.assertEqual(resposta.status_code, 400)

        self.asana.falha = False
        resposta = self.suporte.post(AGENDA + "asana/", {"cartao": estado["cartao"]}, format="json")
        self.assertEqual(resposta.status_code, 204, resposta.content)
        self.assertEqual((self.asana.criados, self.linhas()[0]["asana"]["falta"]), (1, False))

    def test_agendado_antes_de_ligar_o_asana_pode_ser_enviado(self):
        with override_settings(ASANA_TOKEN=None):
            self.marcar()
            self.assertIsNone(self.linhas()[0]["asana"])
        linha = self.linhas()[0]
        self.assertEqual((linha["asana"]["cartao"], linha["asana"]["falta"]), (None, True))
        resposta = self.suporte.post(AGENDA + "asana/", {"previsoes": linha["previsoes"]}, format="json")
        self.assertEqual(resposta.status_code, 204, resposta.content)
        self.assertEqual((self.asana.criados, self.asana.coluna()), (1, "agendados"))

    def test_cartao_apagado_no_asana_e_criado_de_novo(self):
        self.marcar()
        self.asana.sumido = True
        self.reagendar(self.linhas()[0]["previsoes"], self.data, horario="09:00", confirmada=True)
        self.assertEqual(self.asana.criados, 2)
        self.assertEqual(CartaoAsana.objects.get().gid, "c2")

    def excluir(self, previsao):
        self.assertEqual(self.suporte.delete(f"{API}previsoes/{previsao.pk}/").status_code, 204)

    def test_excluir_a_previsao_encerra_o_cartao(self):
        self.marcar()
        primeira, segunda = PrevisaoTreinamento.objects.order_by("unidade_codigo")
        self.excluir(segunda)  # ainda sobra uma unidade: o cartão continua aberto, só atualizado
        campos = self.asana.de("put", "c1")[-1]
        self.assertEqual((campos["completed"], campos["name"].startswith("CANCELADO")), (False, False))
        self.assertNotIn("Escola Exemplo", campos["notes"])

        colunas = len(self.asana.de("post", "addProject"))
        self.excluir(primeira)
        campos = self.asana.de("put", "c1")[-1]
        self.assertTrue(campos["name"].startswith("CANCELADO - TREINAMENTO SOC"))
        self.assertEqual((campos["completed"], self.asana.criados), (True, 1))
        self.assertEqual(len(self.asana.de("post", "addProject")), colunas)  # não muda de coluna

    def test_encerramento_que_falhou_vai_no_proximo_envio(self):
        self.marcar(unidades=["10"])
        self.asana.falha = True
        self.excluir(PrevisaoTreinamento.objects.get())
        self.assertTrue(CartaoAsana.objects.get().pendente)
        self.asana.falha = False
        self.marcar(unidades=["11"], data=str(self.data + timedelta(days=3)))
        self.assertTrue(self.asana.de("put", "c1")[-1]["name"].startswith("CANCELADO"))
        self.assertFalse(CartaoAsana.objects.filter(pendente=True).exists())

    def test_nao_se_aplica_em_tudo_encerra_e_desfazer_reabre(self):
        self.marcar(unidades=["10"])
        resposta = self.suporte.post(API + "dispensas/", {"empresa": "1", "unidades": ["10"],
                                                          "treinamentos": [self.treinamento.pk]}, format="json")
        self.assertEqual(resposta.status_code, 201, resposta.content)
        self.assertTrue(self.asana.de("put", "c1")[-1]["name"].startswith("CANCELADO"))

        dispensa = DispensaTreinamento.objects.get()
        self.assertEqual(self.suporte.delete(f"{API}dispensas/{dispensa.pk}/").status_code, 204)
        campos = self.asana.de("put", "c1")[-1]
        self.assertEqual((campos["completed"], campos["name"].startswith("TREINAMENTO")), (False, True))

    def anexar(self, registros, nome, conteudo):
        resposta = self.suporte.post(API + "comprovantes/", {
            "registros": ",".join(map(str, registros)), "arquivo": SimpleUploadedFile(nome, conteudo)}, format="multipart")
        self.assertEqual(resposta.status_code, 201, resposta.content)
        return resposta.json()["id"]

    def descricoes(self):
        return [d["html_notes"] for d in self.asana.de("put", "c1") if "html_notes" in d]

    def test_comprovante_vai_para_o_cartao_e_sai_se_for_retirado(self):
        self.data = hoje()
        self.marcar()
        ids = self.registrar(["10", "11"])
        imagem = self.anexar(ids, "chamada.png", b"\x89PNG\r\n\x1a\n" + b"0" * 20)
        [envio] = self.asana.de("post", "attachments")
        self.assertEqual((envio["parent"], envio["nome"], envio["tipo"]), ("c1", "chamada.png", "image/png"))
        self.assertIn('<img data-asana-gid="a1"/>', self.descricoes()[-1])
        self.assertIn("Escola Exemplo", self.descricoes()[-1])

        self.anexar(ids, "lista.pdf", b"%PDF-1.4 teste")  # PDF fica só nos anexos; a imagem não vai duas vezes
        self.assertEqual(len(self.asana.de("post", "attachments")), 2)
        self.assertNotIn("a2", self.descricoes()[-1])

        antes = len(self.descricoes())
        self.assertEqual(self.suporte.post(f"{API}comprovantes/{imagem}/retirar/").status_code, 204)
        self.assertEqual([c for m, c, _ in self.asana.pedidos if m == "delete"], ["attachments/a1"])
        self.assertEqual(len(self.descricoes()), antes)  # sem imagem, fica a descrição só com texto
        self.assertIn("notes", self.asana.de("put", "c1")[-1])

    def test_quem_so_consulta_nao_envia(self):
        self.marcar()
        consulta = cliente(pessoa("consulta", permissoes={"consulta_treinamentos": ["consulta"]}))
        resposta = consulta.post(AGENDA + "asana/", {"cartao": CartaoAsana.objects.get().pk}, format="json")
        self.assertEqual(resposta.status_code, 403)


class AsanaDesligadoNosTestesTests(Base):
    def test_os_testes_nunca_usam_o_token_de_verdade(self):
        self.assertIsNone(settings.ASANA_TOKEN)
        self.assertEqual(RegistroTreinamento.objects.count(), 0)
