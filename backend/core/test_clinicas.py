"""Treinamento das clínicas credenciadas."""
import shutil
import tempfile
from datetime import timedelta

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings

from .adocao import hoje
from .models import Prestador, RegistroTreinamento, TreinamentoClinica
from .test_homologacao import cliente, pessoa

API = "/api/homologacao/clinicas/"


class ClinicasTests(TestCase):
    def setUp(self):
        pasta = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, pasta, True)
        ajuste = override_settings(ANEXOS_DIR=pasta)
        ajuste.enable()
        self.addCleanup(ajuste.disable)
        Prestador.objects.create(codigo="50", nome="CLINICA EXEMPLO", cidade="Cidade", uf="PR")
        self.suporte = cliente(pessoa("rita", {"registro_treinamento": ["consulta", "inclusao"],
                                              "consulta_treinamentos": ["consulta", "exclusao"]}))

    def registrar(self, **campos):
        dados = {"clinica_codigo": "50", "data": str(hoje()), "instrutor": "Rita", "assunto": "Utilização do sistema SOC",
                 "participantes": ["Pessoa Um", "Pessoa Um", "Pessoa Dois"], **campos}
        return self.suporte.post(API, dados, format="json")

    def test_registra_com_a_clinica_da_lista_ou_digitada(self):
        dados = self.suporte.get(API).json()
        self.assertEqual(dados["clinicas"], [{"codigo": "50", "nome": "CLINICA EXEMPLO", "local": "Cidade/PR"}])
        self.assertEqual(self.registrar().status_code, 201)
        self.assertEqual(self.registrar(clinica_codigo="", clinica_nome="Clínica Nova", horario="14:00").status_code, 201)
        linhas = self.suporte.get(API + "registros/").json()
        self.assertEqual({l["clinica"] for l in linhas}, {"CLINICA EXEMPLO", "Clínica Nova"})
        self.assertEqual(len(linhas[0]["participantes"]), 2)
        self.assertFalse(RegistroTreinamento.objects.exists())  # não entra nos treinamentos das instituições

    def test_recusa_o_que_falta(self):
        for campos in ({"clinica_codigo": "", "clinica_nome": " "}, {"clinica_codigo": "999"}, {"participantes": []},
                       {"data": str(hoje() + timedelta(days=1))}, {"instrutor": ""}, {"assunto": ""}):
            self.assertEqual(self.registrar(**campos).status_code, 400, campos)
        self.assertFalse(TreinamentoClinica.objects.exists())

    def test_comprovante_e_cancelamento(self):
        pk = self.registrar().json()["id"]
        arquivo = SimpleUploadedFile("chamada.png", b"\x89PNG\r\n\x1a\n" + b"0" * 20)
        self.assertEqual(self.suporte.post(f"{API}{pk}/comprovante/", {"arquivo": arquivo}, format="multipart").status_code, 201)
        self.assertEqual(self.suporte.get(f"{API}{pk}/arquivo/").status_code, 200)
        ruim = SimpleUploadedFile("x.png", b"nao sou imagem")
        self.assertEqual(self.suporte.post(f"{API}{pk}/comprovante/", {"arquivo": ruim}, format="multipart").status_code, 400)

        self.assertEqual(self.suporte.delete(f"{API}{pk}/").status_code, 204)
        self.assertEqual(self.suporte.get(API + "registros/").json(), [])
        self.assertIsNotNone(TreinamentoClinica.objects.get().cancelado_em)  # guardado
        self.assertEqual(self.suporte.get(f"{API}{pk}/arquivo/").status_code, 404)

    def test_quem_so_consulta_nao_registra_nem_cancela(self):
        pk = self.registrar().json()["id"]
        leitor = cliente(pessoa("leo", {"consulta_treinamentos": ["consulta"]}))
        self.assertEqual(leitor.get(API + "registros/").status_code, 200)
        self.assertEqual(leitor.post(API, {}, format="json").status_code, 403)
        self.assertEqual(leitor.delete(f"{API}{pk}/").status_code, 403)
