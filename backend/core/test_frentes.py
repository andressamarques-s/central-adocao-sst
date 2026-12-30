"""Ficha por frentes: status pelos 7 módulos, implantação de 30 dias, passos das frentes e contatos por frente."""
import importlib
from datetime import timedelta
from unittest import mock

from django.apps import apps
from django.test import TestCase
from django.utils import timezone

from core.acesso import limpar_permissoes
from core.adocao import hoje
from core.frentes import CORTES, DIAS_DE_IMPLANTACAO, MODULOS_DE_USO, uso_da_unidade
from core.models import (AcompanhamentoQuestionario, AtestadoRecebido, Documento, EtapaAcompanhamento, Foto, Modulo, PassoFrente,
                         Questionario, RegistroQuestionario, RegistroTreinamento, Treinamento)
from core.test_homologacao import API, Base, cliente, pessoa


def situacoes(**por_modulo):
    """O que calcular_adocao_unidades devolveria: os módulos não citados ficam SEM MOVIMENTO."""
    modulos = {chave: {"situacao": por_modulo.get(chave, "SEM MOVIMENTO"), "ultima": None, "dias": None}
               for chave, _ in MODULOS_DE_USO}
    return {"10": {"modulos": modulos}}


def com_uso(**por_modulo):
    return mock.patch("core.frentes.calcular_adocao_unidades", return_value=situacoes(**por_modulo))


class StatusTests(Base):
    def status(self, **por_modulo):
        with com_uso(**por_modulo):
            return uso_da_unidade("1", "10")

    def test_cortes_de_5_e_3_em_7(self):
        self.assertEqual(CORTES, [("ATIVO", 5 / 7), ("ATENCAO", 3 / 7)])
        cinco = dict(exames="ATIVO", epi="ATENCAO", plano_acao="ATIVO", atestados="ATIVO", treinamentos="ATIVO")
        uso = self.status(**cinco)
        self.assertEqual((uso["status"], uso["em_uso"], uso["considerados"]), ("ATIVO", 5, 7))
        self.assertEqual(self.status(exames="ATIVO", epi="ATIVO", plano_acao="ATIVO", atestados="ATENCAO")["status"], "ATENCAO")
        self.assertEqual(self.status(exames="ATIVO", epi="ATIVO", plano_acao="ATIVO")["status"], "ATENCAO")
        self.assertEqual(self.status(exames="ATIVO", epi="ATIVO", plano_acao="OCIOSO")["status"], "OCIOSO")

    def test_modulo_sem_medida_nao_conta(self):
        uso = self.status(exames="ATIVO", epi="ATIVO", plano_acao="ATIVO", atestados="ATIVO", treinamentos="NAO SE APLICA",
                          ordem_servico="SO EMPRESA")
        self.assertEqual((uso["status"], uso["em_uso"], uso["considerados"]), ("ATIVO", 4, 5))

    def test_unidade_sem_nenhum_modulo_medido(self):
        uso = self.status(**{chave: "NAO SE APLICA" for chave, _ in MODULOS_DE_USO})
        self.assertEqual((uso["status"], uso["considerados"]), (None, 0))

    def treinar(self, modulo, dias_atras):
        RegistroTreinamento.objects.create(empresa_codigo="1", unidade_codigo="10", treinamento=Treinamento.objects.get(modulo=modulo),
                                           data=hoje() - timedelta(days=dias_atras), instrutor="Marina")

    def test_implantacao_de_30_dias_nao_conta_nem_a_favor_nem_contra(self):
        self.treinar("ordens_servico", 2)
        self.treinar("meusoc", DIAS_DE_IMPLANTACAO)  # passou do prazo
        uso = self.status(exames="ATIVO", epi="ATIVO", plano_acao="ATIVO", atestados="SEM MOVIMENTO", treinamentos="ATIVO",
                          evidencias="ATIVO")
        os_ = next(m for m in uso["modulos"] if m["chave"] == "ordem_servico")
        meusoc = next(m for m in uso["modulos"] if m["chave"] == "atestados")
        self.assertEqual((os_["situacao"], os_["conta"], os_["implantacao_ate"]),
                         ("IMPLANTACAO", False, hoje() - timedelta(days=2) + timedelta(days=DIAS_DE_IMPLANTACAO)))
        self.assertEqual((meusoc["situacao"], meusoc["conta"]), ("SEM MOVIMENTO", True))
        self.assertEqual((uso["em_uso"], uso["considerados"], uso["status"]), (5, 6, "ATIVO"))

    def test_modulo_em_uso_continua_em_uso_mesmo_treinado_agora(self):
        self.treinar("epi", 1)
        uso = self.status(epi="ATIVO")
        self.assertEqual(next(m for m in uso["modulos"] if m["chave"] == "epi")["situacao"], "ATIVO")

    def test_ficha_nao_fala_mais_em_vigente(self):
        with com_uso(exames="ATIVO"):
            ficha = self.ficha()
        self.assertNotIn("vigente", ficha)
        self.assertEqual(ficha["uso"]["status"], "OCIOSO")
        self.assertEqual([f["chave"] for f in ficha["frentes"]],
                         ["carga", "questionario", "evidencias", "exames", "epi", "plano_acao", "ordens_servico", "meusoc"])
        self.assertEqual(ficha["frentes"][2]["documentos"][0], {"nome": "PGR", "ok": False, "texto": "PGR não encontrado", "obrigatorio": True})
        self.assertEqual(ficha["frentes"][5]["plano"], {"acoes": 0, "abertas": 0, "concluidas": 0, "atrasadas": 0})


class PassosTests(Base):
    def frente(self, chave):
        with com_uso():
            return next(f for f in self.ficha()["frentes"] if f["chave"] == chave)

    def marcar(self, frente, passo, cli=None):
        return (cli or self.suporte).post(API + "passos/", {**self.onde, "frente": frente, "passo": passo}, format="json")

    def test_passo_de_treinamento_vem_do_registrar_treinamento(self):
        self.assertIsNone(self.frente("exames")["passos"][0]["feito"])
        self.registrar()  # o treinamento de exames
        feito = self.frente("exames")["passos"][0]["feito"]
        self.assertEqual((feito["automatico"], feito["autor"], feito["data"]), (True, "Marina", str(hoje())))
        self.assertEqual(self.marcar("exames", "treinada").status_code, 400)  # não se marca à mão

    def test_marca_uma_vez_e_desmarca_sem_apagar(self):
        self.assertEqual(self.marcar("epi", "entregas").status_code, 201)
        self.assertEqual(self.marcar("epi", "entregas").status_code, 400)
        for frente, passo in (("epi", "nao_existe"), ("nada", "entregas"), ("epi", "")):
            self.assertEqual(self.marcar(frente, passo).status_code, 400, (frente, passo))
        feito = self.frente("epi")["passos"][1]["feito"]
        self.assertEqual((feito["autor"], feito["automatico"]), ("Marina", False))
        self.assertEqual(self.suporte.delete(API + f"passos/{feito['id']}/").status_code, 204)
        self.assertIsNone(self.frente("epi")["passos"][1]["feito"])
        self.assertEqual(PassoFrente.objects.get().cancelado_por.username, "marina")
        self.assertEqual(self.marcar("epi", "entregas").status_code, 201)  # desmarcado, pode marcar de novo

    def test_desmarcar_exige_exclusao(self):
        sem_exclusao = cliente(pessoa("ines", permissoes={"ficha_unidade": ["consulta", "inclusao"]}))
        self.assertEqual(self.marcar("epi", "entregas", sem_exclusao).status_code, 201)
        id_ = PassoFrente.objects.get().id
        self.assertEqual(sem_exclusao.delete(API + f"passos/{id_}/").status_code, 403)

    def test_contato_por_frente(self):
        postar = lambda **d: self.suporte.post(API + "registros/", {**self.onde, "nota": "Liguei", "metodo": "Ligação", **d},
                                               format="multipart")
        self.assertEqual(postar(frente="nada").status_code, 400)
        self.assertEqual(postar(frente="epi").status_code, 201)
        with com_uso():
            registro = self.ficha()["registros"][0]
        self.assertEqual((registro["tipo"], registro["frente"], registro["frente_nome"]), ("atividade", "epi", "EPI"))

    def test_frentes_vao_nas_opcoes(self):
        frentes = self.suporte.get(API + "opcoes/").json()["frentes"]
        self.assertEqual(frentes[0], {"chave": "carga", "nome": "Carga inicial"})


class AchadosTests(Base):
    """O sistema encontra o dado, alguém confirma (com origem e achado guardados) e, se o dado some, fica o alerta."""

    def setUp(self):
        super().setUp()
        self.agora = timezone.now()

    def passo(self, frente, passo):
        with com_uso():
            f = next(f for f in self.ficha()["frentes"] if f["chave"] == frente)
        return next(p for p in f["passos"] if p["chave"] == passo)

    def documento(self, tipo, dias=10, unidade="10", codigo=None):
        return Documento.objects.create(empresa_codigo="1", codigo_arquivo=codigo or f"{tipo}-{dias}-{unidade}", tipo_ged=tipo,
                                        unidade_codigo=unidade, data_upload=hoje() - timedelta(days=dias),
                                        primeira_vez_visto=self.agora, atualizado_em=self.agora)

    def confirmar(self, frente, passo):
        return self.suporte.post(API + "passos/", {**self.onde, "frente": frente, "passo": passo}, format="json")

    def test_ordem_de_servico_encontrada_confirmada_e_em_alerta_quando_some(self):
        self.assertIsNone(self.passo("ordens_servico", "emissoes")["achado"])
        doc = self.documento("9", dias=7)
        self.documento("9", dias=3, unidade="99")  # de outra unidade: não conta
        achado = self.passo("ordens_servico", "emissoes")["achado"]
        dia = (hoje() - timedelta(days=7)).strftime("%d/%m/%Y")
        self.assertEqual(achado, {"origem": "socged", "origem_nome": "SOCGED", "texto": f"Último registro no SOCGED em {dia}"})
        self.assertEqual(self.confirmar("ordens_servico", "emissoes").status_code, 201)
        passo = self.passo("ordens_servico", "emissoes")
        self.assertEqual((passo["feito"]["origem_nome"], passo["feito"]["achado"], passo["feito"]["autor"], passo["alerta"]),
                         ("SOCGED", f"Último registro no SOCGED em {dia}", "Marina", False))
        Documento.objects.filter(pk=doc.pk).update(removido_no_soc=self.agora)
        passo = self.passo("ordens_servico", "emissoes")
        self.assertEqual((passo["alerta"], passo["feito"] is not None), (True, True))  # continua marcado
        with com_uso():
            historico = self.ficha()["passos"][0]
        self.assertEqual((historico["origem_nome"], historico["sumiu_em"]), ("SOCGED", str(hoje())))
        self.documento("9", dias=1)
        self.assertFalse(self.passo("ordens_servico", "emissoes")["alerta"])
        self.assertIsNone(PassoFrente.objects.get().sumiu_em)

    def test_sem_achado_marca_a_mao_e_nao_tem_alerta(self):
        self.confirmar("meusoc", "atestado")
        passo = self.passo("meusoc", "atestado")
        self.assertEqual((passo["feito"]["origem"], passo["alerta"]), ("", False))

    def test_atestado_pelo_nome_da_unidade(self):
        for nome, dias in (("Sede  Exemplo", 4), ("sede exemplo", 2), ("Outra", 1)):
            AtestadoRecebido.objects.create(empresa_codigo="1", funcionario_hash=f"h{dias}", data_envio=hoje() - timedelta(days=dias),
                                            unidade_nome=nome, primeira_vez_visto=self.agora, atualizado_em=self.agora)
        dia = (hoje() - timedelta(days=2)).strftime("%d/%m/%Y")
        self.assertEqual(self.passo("meusoc", "atestado")["achado"]["texto"], f"Último atestado no Meu SOC em {dia}")

    def test_documentos_legais_pela_regra_do_relatorio(self):
        self.documento("14", dias=30, unidade="")  # PGR da empresa toda vale para a unidade
        self.documento("4", dias=400)  # PCMSO vencido
        self.documento("5", dias=900)  # LTCAT não vence
        self.assertIsNone(self.passo("evidencias", "documentos")["achado"])
        self.documento("4", dias=20)
        self.assertEqual(self.passo("evidencias", "documentos")["achado"]["texto"], "PGR vigente, PCMSO vigente, LTCAT disponível")
        self.documento("40", dias=5)
        self.documento("40", dias=8)
        self.assertTrue(self.passo("evidencias", "evidencias")["achado"]["texto"].startswith("2 documentos · último em"))

    def test_questionario_da_unidade_e_respostas_da_tela_questionarios(self):
        q = Questionario.objects.create(empresa_codigo="1", codigo="77", nome="Clima 2026", data_inicio=hoje(), todos_funcionarios=True,
                                        primeira_vez_visto=self.agora, atualizado_em=self.agora)
        self.assertEqual(self.passo("questionario", "questionario")["achado"]["texto"], f"Clima 2026 · início em {hoje():%d/%m/%Y}")
        self.assertIsNone(self.passo("questionario", "respostas")["achado"])
        a = AcompanhamentoQuestionario.objects.create(empresa_codigo="1", codigo=q.codigo)
        RegistroQuestionario.objects.create(acompanhamento=a, tipo="E-mail", data=hoje(), resumo="Cobrei", autor="Ana")
        achado = self.passo("questionario", "respostas")["achado"]
        self.assertEqual((achado["origem_nome"], achado["texto"]),
                         ("tela Questionários", f"1 registro na tela Questionários · último em {hoje():%d/%m/%Y}"))

    def test_numeros_do_plano_de_acao(self):
        modulo = Modulo.objects.create(nome="Plano de Ação", codigo="221344", chave="x")
        ontem, amanha = (hoje() - timedelta(days=1)).isoformat(), (hoje() + timedelta(days=1)).isoformat()
        for chave, situacao, limite, unidade in (("a", "CONCLUIDA", ontem, "Sede Exemplo"), ("b", "PENDENTE", ontem, "SEDE EXEMPLO"),
                                                 ("c", "EM_ANDAMENTO", amanha, "Sede Exemplo"), ("d", "PENDENTE", ontem, "Outra")):
            Foto.objects.create(modulo=modulo, empresa_codigo="1", hash="h", chave=chave, visto_desde=self.agora, visto_ate=self.agora,
                                dados={"SITUACAO": situacao, "DATA_LIMITE": limite, "UNIDADE": unidade})
        with com_uso():
            plano = next(f for f in self.ficha()["frentes"] if f["chave"] == "plano_acao")["plano"]
        self.assertEqual(plano, {"acoes": 3, "abertas": 2, "concluidas": 1, "atrasadas": 1})

    def test_historico_mostra_quem_desmarcou(self):
        self.confirmar("epi", "entregas")
        self.suporte.delete(API + f"passos/{PassoFrente.objects.get().id}/")
        with com_uso():
            passo = self.ficha()["passos"][0]
        self.assertEqual((passo["passo_texto"], passo["desmarcado_por"], passo["desmarcado_em"]),
                         ("Entregas e validades acompanhadas", "Marina", str(hoje())))


class MigracaoTests(Base):
    def test_ultima_etapa_realizada_vira_passo(self):
        criar = lambda area, resultado, dia, **extra: EtapaAcompanhamento.objects.create(
            empresa_codigo="1", unidade_codigo="10", area=area, resultado=resultado, observacao="ok", autor="Camila",
            data=hoje() - timedelta(days=dia), **extra)
        criar("enfermeira", "pendente", 5)
        criar("enfermeira", "realizado", 3)
        criar("analista", "realizado", 9)
        criar("analista", "pendente", 2)  # a última da analista é pendente: não vira passo
        criar("suporte", "realizado", 1, sobre_uso=True)
        migracao = importlib.import_module("core.migrations.0046_ficha_por_frentes")
        migracao.etapas_para_passos(apps, None)
        passo = PassoFrente.objects.get()
        self.assertEqual((passo.frente, passo.passo, passo.data, passo.autor), ("exames", "periodicos", hoje() - timedelta(days=3), "Camila"))


class CaixinhaQuestionariosTests(TestCase):
    def test_acompanhamento_marca_a_tela_questionarios(self):
        self.assertEqual(limpar_permissoes({"gestao_questionarios": ["consulta"]}),
                         {"questionarios": ["consulta"], "gestao_questionarios": ["consulta"]})
        self.assertEqual(limpar_permissoes({"questionarios": ["consulta", "exportar"], "gestao_questionarios": ["consulta"]}),
                         {"questionarios": ["consulta", "exportar"], "gestao_questionarios": ["consulta"]})
