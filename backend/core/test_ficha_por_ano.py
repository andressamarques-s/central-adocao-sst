"""Ficha da unidade por ano: o que entra em cada ano, o que o sistema sugere e o que é só consulta."""
from datetime import date, datetime, timezone as tz
from unittest import mock

from django.test import TestCase

from core.achados import achados_da_unidade
from core.frentes import frentes_da_unidade
from core.homologacao import ficha
from core.models import (Documento, Empresa, PassoFrente, Questionario, RegistroAcompanhamento, RegistroTreinamento,
                         Treinamento, Unidade)
from core.test_homologacao import API, Base


class FichaDoAnoTests(TestCase):
    def setUp(self):
        self.empresa = Empresa.objects.create(codigo="1", nome="Cliente A")
        self.unidade = Unidade.objects.create(empresa_codigo="1", codigo="10", nome="Centro", nome_busca="CENTRO")
        chaves = {"empresa_codigo": "1", "unidade_codigo": "10", "autor": "Teste"}
        PassoFrente.objects.create(frente="carga", passo="carga_feita", data=date(2026, 12, 1), **chaves)
        RegistroAcompanhamento.objects.create(tipo="nota", texto="de 2026", data=date(2026, 12, 1), **chaves)
        RegistroAcompanhamento.objects.create(tipo="nivel", valor=3, texto="nivel", data=date(2026, 12, 1), **chaves)
        t = Treinamento.objects.filter(modulo="epi").first() or Treinamento.objects.create(nome="EPI teste", modulo="epi")
        RegistroTreinamento.objects.create(empresa_codigo="1", unidade_codigo="10", treinamento=t, data=date(2026, 12, 1))

    def ler(self, ano):
        f = ficha(self.empresa, self.unidade, ano)
        frentes = {x["chave"]: {p["chave"]: bool(p["feito"]) for p in x["passos"]} for x in f["frentes"]}
        return f, frentes

    def test_ano_do_registro(self):
        f, frentes = self.ler(2026)
        self.assertEqual((frentes["carga"]["carga_feita"], frentes["epi"]["treinada"]), (True, True))
        self.assertEqual((len(f["passos"]), len(f["registros"]), f["ano"], f["nivel"]), (1, 2, 2026, 3))

    def test_ano_novo_comeca_em_branco(self):
        f, frentes = self.ler(2027)
        self.assertFalse(any(v for x in frentes.values() for v in x.values()))
        self.assertEqual((f["passos"], f["registros"]), ([], []))
        self.assertTrue(all(t["data"] is None for t in f["treinamentos"]))
        self.assertEqual((f["nivel"], f["pipeline"]), (1, 0))  # nível e etapa recomeçam

    def test_ano_antes_de_tudo(self):
        self.assertEqual(self.ler(2025)[0]["nivel"], 1)


class SugestaoDoAnoTests(TestCase):
    def setUp(self):
        agora = datetime(2026, 9, 1, tzinfo=tz.utc)
        Empresa.objects.create(codigo="1", nome="Cliente A")
        Unidade.objects.create(empresa_codigo="1", codigo="10", nome="Centro", nome_busca="CENTRO")
        for tipo, arquivo in (("40", "a"), ("9", "b")):
            Documento.objects.create(empresa_codigo="1", codigo_arquivo=arquivo, tipo_ged=tipo, unidade_codigo="10",
                                     data_upload=date(2026, 8, 1), primeira_vez_visto=agora, atualizado_em=agora)
        Questionario.objects.create(empresa_codigo="1", codigo="2", nome="Q2026", data_inicio=date(2026, 8, 1), previsto=False,
                                    todos_funcionarios=True, primeira_vez_visto=agora, atualizado_em=agora)
        PassoFrente.objects.create(empresa_codigo="1", unidade_codigo="10", autor="Teste", frente="evidencias", passo="evidencias",
                                   origem="socged", data=date(2026, 12, 1))

    def test_sugestao_so_do_ano(self):
        chaves = {("questionario", "questionario"), ("evidencias", "evidencias"), ("ordens_servico", "emissoes")}
        self.assertTrue(chaves <= set(achados_da_unidade("1", "10", 2026)))
        self.assertFalse(chaves & set(achados_da_unidade("1", "10", 2027)))

    def test_ficha_de_ano_anterior_sem_sugestao_nem_alerta(self):
        Documento.objects.all().delete()
        with mock.patch("core.frentes.hoje", return_value=date(2027, 3, 1)):
            frentes = frentes_da_unidade("1", "10", {"modulos": []}, ano=2026)
        passos = [p for f in frentes for p in f["passos"]]
        self.assertFalse([p for p in passos if p["achado"] or p["alerta"]])
        self.assertTrue([p for p in passos if p["feito"]])
        self.assertIsNone(PassoFrente.objects.get().sumiu_em)


class MarcarPorAnoTests(Base):
    def em_2027(self):
        return mock.patch("core.views_homologacao.hoje", return_value=date(2027, 2, 1))

    def criar(self):
        chaves = {"empresa_codigo": "1", "unidade_codigo": "10", "autor": "Teste", "data": date(2026, 12, 1)}
        return (PassoFrente.objects.create(frente="carga", passo="carga_feita", **chaves),
                RegistroAcompanhamento.objects.create(tipo="nota", texto="de 2026", **chaves))

    def marcar(self):
        return self.suporte.post(API + "passos/", {**self.onde, "frente": "carga", "passo": "carga_feita"}, format="json")

    def test_no_ano_novo_marca_de_novo(self):
        self.criar()
        with self.em_2027():
            self.assertEqual(self.marcar().status_code, 201)

    def test_ano_anterior_nao_desmarca(self):
        passo, nota = self.criar()
        with self.em_2027():
            for caminho in (f"passos/{passo.id}/", f"registros/{nota.id}/"):
                self.assertEqual(self.suporte.delete(API + caminho).status_code, 400, caminho)
        passo.refresh_from_db()
        self.assertIsNone(passo.cancelado_em)

    def test_pedir_o_ano(self):
        self.criar()
        onde = "?empresa=1&unidade=10"
        atual = self.suporte.get(API + "ficha/" + onde).json()
        self.assertEqual(atual["ano"], atual["anos"][0])
        self.assertTrue(atual["atual"])
        antiga = self.suporte.get(API + "ficha/" + onde + "&ano=2025").json()
        self.assertFalse(antiga["atual"])
        self.assertEqual((antiga["ano"], antiga["passos"]), (2025, []))
        self.assertIn(2026, antiga["anos"])
        for ruim in ("abc", "1999", "2999"):
            self.assertEqual(self.suporte.get(API + "ficha/" + onde + "&ano=" + ruim).status_code, 400, ruim)
