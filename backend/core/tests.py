from datetime import date, datetime, timedelta, timezone as tz
from zoneinfo import ZoneInfo

from django.contrib.auth.models import User
from django.test import TestCase
from django.utils import timezone

from core.fotos import gravar_foto
from core.management.commands.sincronizar_fotos import chavear_plano_acao, janelas_mensais
from core.models import Compromisso, Ficha, ExameDaFicha, Foto, Modulo
from core.registros import FONTES, gravar, janelas, para_data
from core.acesso import CHAVES as _TELAS, SOB_LIBERACAO as _SOB

TELAS_ANTIGAS = [t for t in _TELAS if t not in _SOB]  # o que um cadastro antigo via


def entrar_como(cliente, login):
    """client.login não serve com o limite de tentativas (o django-axes exige o pedido): entra direto."""
    cliente.force_login(User.objects.get(username=login))


CAMPOS = ["CODIGO", "SITUACAO"]


def chave(registro):
    return registro["CODIGO"]


class GravarFotoTests(TestCase):

    def setUp(self):
        self.modulo = Modulo.objects.create(nome="Funcionários", codigo="193228", chave="x")
        self.dia1 = datetime(2026, 9, 1, tzinfo=tz.utc)
        self.dia2 = self.dia1 + timedelta(days=1)

    def gravar(self, registros, agora, **kwargs):
        return gravar_foto(self.modulo, "1961593", registros, chave, CAMPOS, agora, **kwargs)

    def test_primeira_foto_cria_uma_versao_por_registro(self):
        resultado = self.gravar([{"CODIGO": "1", "SITUACAO": "Ativo"}, {"CODIGO": "2", "SITUACAO": "Ativo"}], self.dia1)
        self.assertEqual(resultado, (2, 0, 0))
        self.assertEqual(Foto.objects.count(), 2)

    def test_registro_igual_so_avanca_visto_ate(self):
        self.gravar([{"CODIGO": "1", "SITUACAO": "Ativo"}], self.dia1)
        resultado = self.gravar([{"CODIGO": "1", "SITUACAO": "Ativo"}], self.dia2)
        self.assertEqual(resultado, (0, 0, 0))
        foto = Foto.objects.get()
        self.assertEqual((foto.visto_desde, foto.visto_ate, foto.substituido_em), (self.dia1, self.dia2, None))

    def test_registro_alterado_fecha_versao_antiga_e_cria_nova(self):
        self.gravar([{"CODIGO": "1", "SITUACAO": "Ativo"}], self.dia1)
        resultado = self.gravar([{"CODIGO": "1", "SITUACAO": "Afastado"}], self.dia2)
        self.assertEqual(resultado, (0, 1, 0))
        antiga, nova = Foto.objects.order_by("id")
        self.assertEqual((antiga.dados["SITUACAO"], antiga.substituido_em), ("Ativo", self.dia2))
        self.assertEqual((nova.dados["SITUACAO"], nova.substituido_em), ("Afastado", None))

    def test_registro_ausente_e_fechado(self):
        self.gravar([{"CODIGO": "1", "SITUACAO": "Ativo"}, {"CODIGO": "2", "SITUACAO": "Ativo"}], self.dia1)
        resultado = self.gravar([{"CODIGO": "1", "SITUACAO": "Ativo"}], self.dia2)
        self.assertEqual(resultado, (0, 0, 1))
        self.assertEqual(Foto.objects.get(chave="2").substituido_em, self.dia2)

    def test_consulta_parcial_nao_remove_ausentes(self):
        self.gravar([{"CODIGO": "1", "SITUACAO": "Ativo"}, {"CODIGO": "2", "SITUACAO": "Ativo"}], self.dia1)
        resultado = self.gravar([{"CODIGO": "1", "SITUACAO": "Ativo"}], self.dia2, remover_ausentes=False)
        self.assertEqual(resultado, (0, 0, 0))
        self.assertIsNone(Foto.objects.get(chave="2").substituido_em)

    def test_campos_fora_da_lista_nao_sao_gravados(self):
        self.gravar([{"CODIGO": "1", "SITUACAO": "Ativo", "CPF": "12345678900"}], self.dia1)
        self.assertNotIn("CPF", Foto.objects.get().dados)

    def test_escopos_diferentes_nao_se_misturam(self):
        self.gravar([{"CODIGO": "1", "SITUACAO": "Ativo"}], self.dia1, escopo="11")
        resultado = self.gravar([{"CODIGO": "9", "SITUACAO": "Ativo"}], self.dia2, escopo="12")
        self.assertEqual(resultado, (1, 0, 0))
        self.assertIsNone(Foto.objects.get(chave="1").substituido_em)


class ChavearPlanoAcaoTests(TestCase):

    def acao(self, nome, situacao="PENDENTE"):
        return {"NOME_ACAO": nome, "DESCRICAO": "d", "SITUACAO": situacao}

    def test_mesma_acao_em_anos_diferentes_vira_uma_so(self):
        acoes = chavear_plano_acao([[self.acao("FISPQ")], [self.acao("FISPQ")]])
        self.assertEqual(len(acoes), 1)

    def test_acoes_identicas_no_mesmo_ano_sao_numeradas(self):
        acoes = chavear_plano_acao([[self.acao("TEste"), self.acao("TEste"), self.acao("TEste")], [self.acao("TEste")]])
        self.assertEqual(sorted(a["_chave"][-2:] for a in acoes), ["#1", "#2", "#3"])

    def test_situacao_nao_faz_parte_da_chave(self):
        antes = chavear_plano_acao([[self.acao("FISPQ", "PENDENTE")]])
        depois = chavear_plano_acao([[self.acao("FISPQ", "CONCLUIDA")]])
        self.assertEqual(antes[0]["_chave"], depois[0]["_chave"])


class JanelasTests(TestCase):

    def test_mes_recorta_nas_pontas(self):
        self.assertEqual(list(janelas(date(2026, 1, 20), date(2026, 3, 5), "mes")), [
            (date(2026, 1, 20), date(2026, 1, 31)),
            (date(2026, 2, 1), date(2026, 2, 28)),
            (date(2026, 3, 1), date(2026, 3, 5)),
        ])

    def test_trimestre_nunca_passa_de_181_dias(self):
        for a, b in janelas(date(2020, 1, 1), date(2026, 12, 31), "trimestre"):
            self.assertLessEqual((b - a).days, 181)

    def test_semestre_e_ano(self):
        self.assertEqual(list(janelas(date(2025, 5, 1), date(2026, 2, 10), "semestre")), [
            (date(2025, 5, 1), date(2025, 6, 30)),
            (date(2025, 7, 1), date(2025, 12, 31)),
            (date(2026, 1, 1), date(2026, 2, 10)),
        ])
        self.assertEqual(list(janelas(date(2024, 3, 1), date(2025, 1, 15), "ano")), [
            (date(2024, 3, 1), date(2024, 12, 31)),
            (date(2025, 1, 1), date(2025, 1, 15)),
        ])


class ParaDataTests(TestCase):

    def test_formatos_e_datas_impossiveis(self):
        self.assertEqual(para_data("18/03/2026"), date(2026, 3, 18))
        self.assertEqual(para_data("2026-03-18 10:22:00"), date(2026, 3, 18))
        self.assertIsNone(para_data("01/01/2218"))
        self.assertIsNone(para_data(""))


class GravarRegistrosTests(TestCase):

    def setUp(self):
        self.agora = datetime(2026, 9, 30, 5, tzinfo=tz.utc)
        self.depois = self.agora + timedelta(days=1)
        self.inicio, self.fim = date(2026, 8, 1), date(2026, 8, 31)

    def exame(self, ficha, resultado, data="10/08/2026", empresa="1961593", codexame="1"):
        return {"EMPRESA": empresa, "SEQUENCIAFICHA": ficha, "CODFUNCIONARIO": "7", "DATAFICHA": data,
                "TIPOFICHA": "2", "SEQUENCIARESULTADOEXAME": resultado, "CODEXAME": codexame,
                "NOMEEXAME": "Clínico", "DATAEXAME": data, "RESULTADOEXAME": "Normal"}

    def test_exames_viram_fichas_e_exames_sem_duplicar(self):
        linhas = [self.exame("100", "1"), self.exame("100", "2"), self.exame("200", "3")]
        gravar(FONTES["exames"], linhas, "", self.inicio, self.fim, self.agora)
        gravar(FONTES["exames"], linhas, "", self.inicio, self.fim, self.depois)
        self.assertEqual(Ficha.objects.count(), 2)
        self.assertEqual(ExameDaFicha.objects.count(), 3)
        ficha = Ficha.objects.get(sequencia_ficha="100")
        self.assertEqual((ficha.primeira_vez_visto, ficha.atualizado_em), (self.agora, self.depois))

    def test_resultado_do_exame_nao_e_gravado(self):
        gravar(FONTES["exames"], [self.exame("100", "1")], "", self.inicio, self.fim, self.agora)
        self.assertFalse(hasattr(ExameDaFicha.objects.get(), "resultado"))

    def test_registro_que_some_e_marcado_e_volta_se_reaparecer(self):
        gravar(FONTES["exames"], [self.exame("100", "1"), self.exame("200", "2")], "", self.inicio, self.fim, self.agora)
        gravar(FONTES["exames"], [self.exame("100", "1")], "", self.inicio, self.fim, self.depois)
        self.assertEqual(Ficha.objects.get(sequencia_ficha="200").removido_no_soc, self.depois)
        gravar(FONTES["exames"], [self.exame("100", "1"), self.exame("200", "2")], "", self.inicio, self.fim, self.depois)
        self.assertIsNone(Ficha.objects.get(sequencia_ficha="200").removido_no_soc)

    def test_fora_da_janela_nao_e_marcado_como_removido(self):
        gravar(FONTES["exames"], [self.exame("300", "9", data="10/07/2026")], "", date(2026, 7, 1), date(2026, 7, 31), self.agora)
        gravar(FONTES["exames"], [], "", self.inicio, self.fim, self.depois)
        self.assertIsNone(Ficha.objects.get(sequencia_ficha="300").removido_no_soc)

    def test_nome_do_ged_so_e_gravado_em_documentos_da_empresa(self):
        from core.models import Documento
        linhas = [
            {"CD_EMPRESA": "1", "CD_ARQUIVO_GED": "10", "CD_TIPO_GED": "10", "NM_GED": "Atestado_Fulano_de_Tal_1",
             "DT_UPLOAD_ARQUIVO": "2026-08-10"},
            {"CD_EMPRESA": "1", "CD_ARQUIVO_GED": "11", "CD_TIPO_GED": "4", "NM_GED": "PCMSO 2026",
             "DT_UPLOAD_ARQUIVO": "2026-08-10"},
        ]
        gravar(FONTES["ged"], linhas, "1", self.inicio, self.fim, self.agora)
        self.assertEqual(Documento.objects.get(codigo_arquivo="10").nome_ged, "")
        self.assertEqual(Documento.objects.get(codigo_arquivo="11").nome_ged, "PCMSO 2026")

    def test_linhas_repetidas_da_agenda_mantem_hora_de_chegada(self):
        base = {"codigoEmpresa": "573623", "codigoAgendamento": "55", "dataCompromisso": "27/03/2026", "codigoFuncionario": "1"}
        linhas = [{**base, "horaChegada": ""}, {**base, "horaChegada": "08:30"}]
        gravar(FONTES["agenda"], linhas, "573623", date(2026, 3, 1), date(2026, 3, 31), self.agora)
        self.assertEqual(Compromisso.objects.get().hora_chegada, "08:30")


class RoboGravacaoTests(TestCase):

    def setUp(self):
        self.dia1 = datetime(2026, 9, 30, 8, tzinfo=tz.utc)
        self.dia2 = self.dia1 + timedelta(days=1)

    def atestado(self, status, nome="Fulano de Tal"):
        from core.robo.planilhas import hash_funcionario
        return {"funcionario_hash": hash_funcionario("573623", nome), "data_envio": date(2026, 1, 10),
                "unidade_nome": "U", "setor_nome": "S", "cargo_nome": "C", "status": status,
                "analisado": status != "Pendentes", "data_ultima_movimentacao": date(2026, 1, 12)}

    def test_atestado_guarda_historico_de_status_sem_duplicar(self):
        from core.models import AtestadoRecebido
        from core.robo.gravacao import gravar_atestados
        self.assertEqual(gravar_atestados("573623", [self.atestado("Pendentes")], self.dia1), (1, 0))
        self.assertEqual(gravar_atestados("573623", [self.atestado("Aprovados")], self.dia2), (0, 1))
        atestado = AtestadoRecebido.objects.get()
        self.assertEqual([h["status"] for h in atestado.historico_status], ["Pendentes", "Aprovados"])
        self.assertNotIn("Fulano", str(AtestadoRecebido.objects.values().first()))

    def test_dois_envios_no_mesmo_dia_viram_dois_registros(self):
        from core.models import AtestadoRecebido
        from core.robo.gravacao import gravar_atestados
        gravar_atestados("573623", [self.atestado("Pendentes"), self.atestado("Aprovados")], self.dia1)
        self.assertEqual(AtestadoRecebido.objects.count(), 2)

    def test_mudanca_de_saldo_vira_movimentacao(self):
        from core.models import MovimentacaoEstoque, SaldoEstoque
        from core.robo.gravacao import gravar_estoque
        item = {"empresa_codigo": "573623", "unidade_codigo": "16", "tipo": "EPI", "item_codigo": "10", "tamanho": "",
                "unidade_nome": "U", "item_nome": "Calçado", "quantidade_minima": 30, "saldo": 50, "ca": "26092"}
        gravar_estoque([item], self.dia1)
        self.assertEqual(gravar_estoque([{**item, "saldo": 45}], self.dia2), (0, 1, 0))
        mov = MovimentacaoEstoque.objects.get()
        self.assertEqual((mov.saldo_anterior, mov.saldo_novo), (50, 45))
        self.assertEqual(gravar_estoque([], self.dia2)[2], 1)
        self.assertIsNotNone(SaldoEstoque.objects.get().removido_no_soc)

    def test_dose_de_vacina_nao_duplica(self):
        from core.models import DoseVacina
        from core.robo.gravacao import gravar_vacinas
        dose = {"funcionario_hash": "h", "vacina": "Hepatite B", "dose": 1, "data_aplicacao": date(2023, 8, 30),
                "data_proxima_dose": None, "campanha": "", "unidade_atendimento": "", "local_administracao": "",
                "unidade_nome": "", "setor_nome": "", "cargo_nome": "", "validade": ""}
        self.assertEqual(gravar_vacinas("573623", [dose, {**dose, "dose": 2}], self.dia1), (2, 0))
        self.assertEqual(gravar_vacinas("573623", [dose], self.dia2), (0, 1))
        self.assertEqual(DoseVacina.objects.count(), 2)

    def test_mesma_dose_em_campanhas_diferentes_e_linhas_repetidas(self):
        from core.models import DoseVacina
        from core.robo.gravacao import gravar_vacinas
        dose = {"funcionario_hash": "h", "vacina": "Febre Amarela", "dose": 1, "data_aplicacao": date(2023, 2, 15),
                "data_proxima_dose": None, "campanha": "Febre Amarela - 2023", "unidade_atendimento": "",
                "local_administracao": "", "unidade_nome": "", "setor_nome": "", "cargo_nome": "", "validade": ""}
        outra_campanha = {**dose, "campanha": "Campanha contra a gripe - 2024", "data_aplicacao": date(2023, 3, 4)}
        gravar_vacinas("573623", [dose, outra_campanha, dose], self.dia1)
        self.assertEqual(DoseVacina.objects.count(), 3)
        gravar_vacinas("573623", [dose, outra_campanha, dose], self.dia2)
        self.assertEqual(DoseVacina.objects.count(), 3)


class QuestionarioGravacaoTests(TestCase):

    def setUp(self):
        self.agora = datetime(2026, 10, 1, 8, tzinfo=tz.utc)
        self.detalhe = {"anonimo": True, "modelo": "PROART", "links_gerados": 142, "links_respondidos": 79, "links_pendentes": 63,
                        "todos_funcionarios": True, "publico_alvo": []}

    def test_encerrado_e_ja_lido_nao_e_aberto_de_novo(self):
        from core.robo.gravacao import gravar_lista_questionarios, gravar_totais_questionario
        itens = [{"codigo": "8", "nome": "CX7", "data_inicio": "27/05/2026", "data_fim": "05/06/2026"},
                 {"codigo": "14", "nome": "PROART", "data_inicio": "28/09/2026", "data_fim": "30/10/2026"}]
        primeira = gravar_lista_questionarios("630374", itens, self.agora)
        self.assertEqual(sorted(q.codigo for q in primeira), ["14", "8"])  # nunca lidos: abre todos
        for questionario in primeira:
            gravar_totais_questionario(questionario, self.detalhe, self.agora)
        mais_tarde = self.agora + timedelta(hours=7)  # passou da janela de leitura recente
        segunda = gravar_lista_questionarios("630374", itens, mais_tarde)
        self.assertEqual([q.codigo for q in segunda], ["14"])  # o 8 terminou em junho e o público já foi lido: não muda mais

    def test_questionario_lido_ha_pouco_nao_e_aberto_de_novo_ao_retomar(self):
        from core.robo.gravacao import gravar_lista_questionarios, gravar_totais_questionario
        itens = [{"codigo": "14", "nome": "PROART", "data_inicio": "28/09/2026", "data_fim": "30/10/2026"}]
        [questionario] = gravar_lista_questionarios("630374", itens, self.agora)
        gravar_totais_questionario(questionario, self.detalhe, self.agora)
        retomada = self.agora + timedelta(hours=2)  # depois do captcha, no mesmo dia
        self.assertEqual(gravar_lista_questionarios("630374", itens, retomada), [])
        self.assertEqual(len(gravar_lista_questionarios("630374", itens, retomada, reler_todos=True)), 1)
        depois = self.agora + timedelta(hours=7)  # a leitura seguinte atualiza os totais
        self.assertEqual(len(gravar_lista_questionarios("630374", itens, depois)), 1)

    def test_encerrado_sem_publico_lido_e_aberto_de_novo(self):
        from core.robo.gravacao import gravar_lista_questionarios, gravar_totais_questionario
        itens = [{"codigo": "8", "nome": "CX7", "data_inicio": "27/05/2026", "data_fim": "05/06/2026"}]
        primeira = gravar_lista_questionarios("630374", itens, self.agora)
        sem_publico = {k: v for k, v in self.detalhe.items() if k not in ("todos_funcionarios", "publico_alvo")}
        gravar_totais_questionario(primeira[0], sem_publico, self.agora)  # gravado antes de 06/10/2026
        self.assertEqual([q.codigo for q in gravar_lista_questionarios("630374", itens, self.agora)], ["8"])

    def test_historico_so_cresce_quando_os_totais_mudam(self):
        from core.models import Questionario
        from core.robo.gravacao import gravar_lista_questionarios, gravar_totais_questionario
        [questionario] = gravar_lista_questionarios(
            "630374", [{"codigo": "14", "nome": "P", "data_inicio": "28/09/2026", "data_fim": "30/10/2026"}], self.agora)
        self.assertTrue(gravar_totais_questionario(questionario, self.detalhe, self.agora))
        self.assertFalse(gravar_totais_questionario(questionario, self.detalhe, self.agora))
        self.assertTrue(gravar_totais_questionario(questionario, {**self.detalhe, "links_respondidos": 80, "links_pendentes": 62}, self.agora))
        self.assertEqual(len(Questionario.objects.get().historico_totais), 2)

    def test_previsto_fica_sem_totais_e_e_aberto_de_novo(self):
        from core.models import Questionario
        from core.robo.gravacao import gravar_lista_questionarios, gravar_totais_questionario
        item = [{"codigo": "20", "nome": "Futuro", "data_inicio": "10/11/2026", "data_fim": "30/11/2026"}]
        [questionario] = gravar_lista_questionarios("630252", item, self.agora)
        previsto = {"anonimo": True, "modelo": "PROART", "previsto": True,
                    "links_gerados": None, "links_respondidos": None, "links_pendentes": None}
        self.assertFalse(gravar_totais_questionario(questionario, previsto, self.agora))
        salvo = Questionario.objects.get()
        self.assertTrue(salvo.previsto)
        self.assertEqual(salvo.historico_totais, [])
        self.assertEqual(len(gravar_lista_questionarios("630252", item, self.agora)), 1)  # abre de novo na próxima


class JanelasMensaisTests(TestCase):

    def test_meses_de_calendario_atravessando_o_ano(self):
        janelas = list(janelas_mensais(date(2026, 12, 15), 1, 2))
        self.assertEqual(janelas, [
            (date(2026, 11, 1), date(2026, 11, 30)),
            (date(2026, 12, 1), date(2026, 12, 31)),
            (date(2027, 1, 1), date(2027, 1, 31)),
            (date(2027, 2, 1), date(2027, 2, 28)),
        ])


class AdocaoTests(TestCase):

    def setUp(self):
        from core.models import Empresa
        self.agora = datetime(2026, 9, 1, tzinfo=tz.utc)
        Empresa.objects.create(codigo="1", nome="Cliente A")
        Empresa.objects.create(codigo="2", nome="Cliente B")

    def test_classificar_segue_a_regua_do_monitor_antigo(self):
        from core.adocao import classificar
        self.assertEqual([classificar(d) for d in (None, 0, 60, 61, 90, 91)],
                         ["SEM MOVIMENTO", "ATIVO", "ATIVO", "ATENCAO", "ATENCAO", "OCIOSO"])

    def test_situacao_medida_no_fim_do_periodo_e_quantidade_so_dentro_dele(self):
        from core.adocao import calcular_adocao
        for seq, dia in (("1", date(2025, 1, 10)), ("2", date(2026, 7, 20)), ("3", date(2026, 9, 15))):
            Ficha.objects.create(empresa_codigo="1", sequencia_ficha=seq, data_ficha=dia,
                                 primeira_vez_visto=self.agora, atualizado_em=self.agora)
        exames = calcular_adocao(["1", "2"], date(2026, 1, 1), date(2026, 9, 1))
        self.assertEqual(exames["1"]["modulos"]["exames"],
                         {"situacao": "ATIVO", "ultima": date(2026, 7, 20), "dias": 43, "qtd": 1})
        self.assertEqual(exames["2"]["modulos"]["exames"]["situacao"], "SEM MOVIMENTO")
        self.assertEqual((exames["1"]["amplitude"], exames["1"]["vitalidade"]), (1, 1))

    def test_plano_de_acao_conta_conclusao_e_mudanca_de_situacao(self):
        from core.adocao import calcular_adocao
        modulo = Modulo.objects.create(nome="Plano de Ação", codigo="221344", chave="x")
        base = dict(modulo=modulo, empresa_codigo="1", hash="h")
        # Ação criada e só vista uma vez: não é movimento do cliente
        Foto.objects.create(chave="a", dados={"SITUACAO": "PENDENTE", "DATA_CONCLUSAO": ""},
                            visto_desde=self.agora, visto_ate=self.agora, **base)
        # Ação que mudou de situação em 10/09 e foi concluída em 2026-09-12
        Foto.objects.create(chave="b", dados={"SITUACAO": "PENDENTE", "DATA_CONCLUSAO": ""},
                            visto_desde=self.agora, visto_ate=self.agora, substituido_em=self.agora + timedelta(days=9), **base)
        Foto.objects.create(chave="b", dados={"SITUACAO": "CONCLUIDA", "DATA_CONCLUSAO": "2026-09-12"},
                            visto_desde=self.agora + timedelta(days=9), visto_ate=self.agora + timedelta(days=9), **base)
        plano = calcular_adocao(["1"], date(2026, 9, 1), date(2026, 9, 30), por_mes=True)["1"]["modulos"]["plano_acao"]
        self.assertEqual((plano["ultima"], plano["qtd"], plano["por_mes"]), (date(2026, 9, 12), 2, {"2026-09": 2}))


class ApiAdocaoTests(TestCase):

    def setUp(self):
        from django.contrib.auth.models import User
        from core.models import Empresa, PerfilAcesso
        self.a = Empresa.objects.create(codigo="1", nome="Cliente A")
        Empresa.objects.create(codigo="2", nome="Cliente B")
        Empresa.objects.create(codigo="3", nome="Inativa", ativo=False)
        cliente = User.objects.create_user("cliente", password="x")
        PerfilAcesso.objects.create(usuario=cliente, telas=TELAS_ANTIGAS).empresas.add(self.a)
        equipe = User.objects.create_user("equipe", password="x")
        PerfilAcesso.objects.create(usuario=equipe, todas_empresas=True, telas=TELAS_ANTIGAS)
        User.objects.create_user("sem_perfil", password="x")

    def painel(self, usuario):
        entrar_como(self.client, usuario)
        return self.client.get("/api/adocao/?inicio=2026-01-01&fim=2026-09-30")

    def test_sem_login_nao_acessa(self):
        self.assertEqual(self.client.get("/api/adocao/").status_code, 403)

    def test_cliente_ve_so_as_proprias_empresas(self):
        self.assertEqual([e["codigo"] for e in self.painel("cliente").json()["empresas"]], ["1"])
        self.assertEqual(self.client.get("/api/adocao/2/").status_code, 404)
        self.assertEqual(self.client.get("/api/adocao/1/").status_code, 200)

    def test_equipe_ve_todas_as_ativas(self):
        self.assertEqual([e["codigo"] for e in self.painel("equipe").json()["empresas"]], ["1", "2"])

    def test_usuario_sem_perfil_nao_ve_nada(self):
        self.assertEqual(self.painel("sem_perfil").status_code, 403)  # sem cadastro de acesso: nenhuma tela

    def test_periodo_invalido(self):
        entrar_como(self.client, "equipe")
        self.assertEqual(self.client.get("/api/adocao/?inicio=2026-09-30&fim=2026-01-01").status_code, 400)


class PresencaTreinamentoTests(TestCase):

    def linha(self, func, turma, dia, presente):
        return {"CODIGOEMPRESA": "573623", "CODIGOFUNCIONARIO": func, "NOMEFUNCIONARIO": "Fulano", "CPFFUNCIONARIO": "1",
                "NOMETURMA": turma, "DATALISTA": dia, "PRESENTE": presente, "NOMEUNIDADE": "Unidade"}

    def test_chamadas_do_mesmo_dia_viram_uma_linha_com_contagem(self):
        from core.models import PresencaTreinamento
        agora = datetime(2026, 10, 2, tzinfo=tz.utc)
        registros = [self.linha("1", "Turma A", "06/05/2026", "não"), self.linha("1", "Turma A", "06/05/2026", "sim"),
                     self.linha("1", "Turma A", "07/05/2026", "sim"), self.linha("2", "Turma A", "06/05/2026", "não")]
        gravar(FONTES["presenca"], registros, "573623", date(2026, 1, 1), date(2026, 12, 31), agora)
        linhas = {(p.funcionario_codigo, p.data_lista): (p.chamadas, p.presencas) for p in PresencaTreinamento.objects.all()}
        self.assertEqual(linhas, {("1", date(2026, 5, 6)): (2, 1), ("1", date(2026, 5, 7)): (1, 1),
                                  ("2", date(2026, 5, 6)): (1, 0)})

    def test_adocao_conta_turmas_distintas(self):
        from core.adocao import calcular_adocao
        agora = datetime(2026, 10, 2, tzinfo=tz.utc)
        registros = [self.linha("1", "Turma A", "06/05/2026", "sim"), self.linha("1", "Turma A", "07/05/2026", "sim"),
                     self.linha("1", "Turma B", "21/09/2026", "sim")]
        gravar(FONTES["presenca"], registros, "573623", date(2026, 1, 1), date(2026, 12, 31), agora)
        t = calcular_adocao(["573623"], date(2026, 1, 1), date(2026, 9, 30), por_mes=True)["573623"]["modulos"]["treinamentos"]
        self.assertEqual((t["situacao"], t["ultima"], t["qtd"], t["por_mes"]),
                         ("ATIVO", date(2026, 9, 21), 2, {"2026-05": 1, "2026-09": 1}))


class AdocaoPorUnidadeTests(TestCase):

    def setUp(self):
        from django.contrib.auth.models import User
        from core.models import Empresa, PerfilAcesso, Unidade
        self.agora = datetime(2026, 9, 1, tzinfo=tz.utc)
        Empresa.objects.create(codigo="1", nome="Cliente A", tipo="hospital")  # os 14 módulos
        Empresa.objects.create(codigo="2", nome="Cliente B")
        self.u10 = Unidade.objects.create(empresa_codigo="1", codigo="10", nome="Colégio Centro", nome_busca="COLEGIO CENTRO")
        Unidade.objects.create(empresa_codigo="1", codigo="11", nome="Colégio Norte", nome_busca="COLEGIO NORTE")
        Unidade.objects.create(empresa_codigo="1", codigo="12", nome="Antiga", nome_busca="ANTIGA", ativa=False)
        # Agenda traz a unidade pelo nome (com acento/caixa diferentes); GED pelo código
        Compromisso.objects.create(empresa_codigo="1", codigo_agendamento="a1", unidade_nome="colegio  centro",
                                   data_compromisso=date(2026, 8, 20), primeira_vez_visto=self.agora, atualizado_em=self.agora)
        from core.models import Documento
        Documento.objects.create(empresa_codigo="1", codigo_arquivo="d1", tipo_ged="9", unidade_codigo="11",
                                 data_upload=date(2026, 3, 1), primeira_vez_visto=self.agora, atualizado_em=self.agora)
        diretor = User.objects.create_user("diretor", password="x")
        PerfilAcesso.objects.create(usuario=diretor, telas=TELAS_ANTIGAS).unidades.add(self.u10)
        equipe = User.objects.create_user("equipe", password="x")
        PerfilAcesso.objects.create(usuario=equipe, todas_empresas=True, telas=TELAS_ANTIGAS)

    def test_situacao_por_unidade_liga_nome_e_codigo(self):
        from core.adocao import alcance, calcular_adocao_unidades
        r = calcular_adocao_unidades("1", date(2026, 1, 1), date(2026, 9, 1))
        self.assertEqual(set(r), {"10", "11"})  # a inativa sem movimento fica de fora
        self.assertEqual(r["10"]["modulos"]["agenda"]["situacao"], "ATIVO")
        self.assertEqual(r["11"]["modulos"]["ordem_servico"]["situacao"], "OCIOSO")
        self.assertEqual(r["10"]["modulos"]["questionarios"]["situacao"], "SEM MOVIMENTO")
        self.assertAlmostEqual(alcance(r), 1 / 14 * 100)

    def test_diretor_ve_so_a_propria_unidade_e_nao_a_empresa(self):
        entrar_como(self.client, "diretor")
        self.assertTrue(self.client.get("/api/sessao/").json()["so_unidades"])
        painel = self.client.get("/api/adocao/").json()
        self.assertEqual((painel["empresas"], [u["codigo"] for u in painel["unidades_liberadas"]]), ([], ["10"]))
        self.assertEqual(self.client.get("/api/adocao/1/").status_code, 404)
        unidades = self.client.get("/api/adocao/1/unidades/").json()
        self.assertEqual([u["codigo"] for u in unidades["unidades"]], ["10"])
        self.assertIsNone(unidades["alcance"])
        self.assertIn("questionarios", unidades["unidades"][0]["modulos"])  # desde o público do "Configurar link"
        self.assertEqual(self.client.get("/api/adocao/1/unidades/10/").status_code, 200)
        self.assertEqual(self.client.get("/api/adocao/1/unidades/11/").status_code, 404)
        self.assertEqual(self.client.get("/api/adocao/2/unidades/").status_code, 404)

    def test_equipe_ve_todas_as_unidades(self):
        entrar_como(self.client, "equipe")
        unidades = self.client.get("/api/adocao/1/unidades/?inicio=2026-01-01&fim=2026-09-01").json()
        self.assertEqual([u["codigo"] for u in unidades["unidades"]], ["10", "11"])
        self.assertEqual(unidades["acesso"], "inteira")
        self.assertIn("epi", unidades["unidades"][0]["modulos"])

    def test_sede_administrativa_nao_conta_modulos_de_hospital(self):
        from core.adocao import alcance, calcular_adocao, calcular_adocao_unidades, tipo_padrao
        from core.models import Empresa
        self.assertEqual((tipo_padrao("HX1 - HOSPITAL EXEMPLO DE MANAUS"), tipo_padrao("UX1/SEDE - UNIÃO SUL")), ("hospital", "sede"))
        Empresa.objects.filter(codigo="1").update(tipo="")  # "Cliente A" no nome = sede administrativa
        e = calcular_adocao(["1"], date(2026, 1, 1), date(2026, 9, 1))["1"]
        self.assertEqual((e["total"], e["modulos"]["agenda"]["situacao"], e["amplitude"]), (10, "NAO SE APLICA", 1))
        r = calcular_adocao_unidades("1", date(2026, 1, 1), date(2026, 9, 1))
        self.assertEqual(r["10"]["modulos"]["agenda"]["situacao"], "NAO SE APLICA")
        self.assertAlmostEqual(alcance(r), 1 / 10 * 100 / 2)  # a unidade 11 usou OS; a 10 só tinha agenda

    def test_equipe_ajusta_modulos_aplicaveis_e_cliente_nao(self):
        from core.adocao import calcular_adocao
        url = "/api/empresas/1/configuracao/"
        entrar_como(self.client, "diretor")
        self.assertEqual(self.client.patch(url, {"tipo": "sede"}, content_type="application/json").status_code, 403)
        entrar_como(self.client, "equipe")
        r = self.client.patch(url, {"modulos_aplicaveis": ["agenda", "exames", "nao_existe"]}, content_type="application/json")
        self.assertEqual(r.status_code, 400)
        r = self.client.patch(url, {"modulos_aplicaveis": ["agenda", "exames"]}, content_type="application/json").json()
        self.assertEqual(r["aplicaveis"], ["exames", "agenda"])
        self.assertEqual(calcular_adocao(["1"], date(2026, 1, 1), date(2026, 9, 1))["1"]["total"], 2)
        empresa = self.client.get("/api/adocao/1/?inicio=2026-01-01&fim=2026-09-01").json()
        self.assertEqual((empresa["total_modulos"], empresa["configuracao"]["modulos_aplicaveis"]), (2, ["exames", "agenda"]))
        # Voltar ao padrão do tipo
        r = self.client.patch(url, {"modulos_aplicaveis": None, "tipo": "sede"}, content_type="application/json").json()
        self.assertEqual(len(r["aplicaveis"]), 10)


class ConvocacaoTests(TestCase):

    def setUp(self):
        from django.contrib.auth.models import User
        from core.models import Empresa, PerfilAcesso, Unidade
        Empresa.objects.create(codigo="1", nome="Cliente A")
        Unidade.objects.create(empresa_codigo="1", codigo="10", nome="Colégio Centro", nome_busca="COLEGIO CENTRO")
        self.dia1 = datetime(2026, 10, 1, tzinfo=tz.utc)
        self.dia8 = datetime(2026, 10, 8, tzinfo=tz.utc)
        equipe = User.objects.create_user("equipe", password="x")
        PerfilAcesso.objects.create(usuario=equipe, todas_empresas=True, pode_enviar_email=True, telas=TELAS_ANTIGAS)
        cliente = User.objects.create_user("cliente", password="x")
        PerfilAcesso.objects.create(usuario=cliente, telas=TELAS_ANTIGAS).empresas.add(Empresa.objects.get(codigo="1"))

    def linha(self, func="7", exame="CLINICO", refazer="20/10/2026", pedido="20/10/2025", **extra):
        return {"CODIGOEMPRESA": "1", "CODIGOFUNCIONARIO": func, "NOME": "Fulana", "CPFFUNCIONARIO": "123",
                "CODIGOEXAME": exame, "EXAME": "Exame clínico", "UNIDADE": "colegio centro", "CNPJUNIDADE": "1/0001",
                "DATAADMISSAO": "01/02/2020", "ULTIMOPEDIDO": pedido, "DATARESULTADO": pedido, "PERIODICIDADE": "12",
                "REFAZER": refazer, **extra}

    def test_refazer_calculado_quando_o_soc_nao_informa(self):
        from core.convocacao import calcular_refazer
        self.assertEqual(calcular_refazer(date(2027, 1, 1), None, None, None, 12), (date(2027, 1, 1), False))
        self.assertEqual(calcular_refazer(None, None, date(2025, 3, 31), None, 6), (date(2025, 9, 30), True))
        self.assertEqual(calcular_refazer(None, None, None, date(2020, 2, 1), 12), (date(2021, 2, 1), True))
        self.assertEqual(calcular_refazer(None, None, None, None, 12), (None, False))

    def test_versao_nova_quando_o_refazer_muda_e_cpf_so_na_linha_completa(self):
        from core.convocacao import gravar
        from core.models import ConvocacaoExame
        por_nome = {"COLEGIO CENTRO": "10"}
        self.assertEqual(gravar("1", [self.linha()], ["7"], self.dia1, por_nome), (1, 0, 0))
        self.assertEqual(gravar("1", [self.linha()], ["7"], self.dia8, por_nome), (0, 0, 0))
        self.assertEqual(gravar("1", [self.linha(refazer="20/10/2027", pedido="15/10/2026")], ["7"], self.dia8, por_nome), (0, 1, 0))
        versoes = ConvocacaoExame.objects.order_by("visto_desde", "id")
        self.assertEqual([(v.refazer, v.substituido_em is None) for v in versoes],
                         [(date(2026, 10, 20), False), (date(2027, 10, 20), True)])
        self.assertEqual(versoes[0].unidade_codigo, "10")
        # CPF fica só na linha completa do SOC (consulta), não nas colunas da tela
        primeira = ConvocacaoExame.objects.values().first()
        self.assertEqual(primeira.pop("dados_soc")["CPFFUNCIONARIO"], "123")
        self.assertNotIn("123", str(primeira))

    def test_lote_com_erro_nao_remove_exames(self):
        from core.convocacao import gravar
        from core.models import ConvocacaoExame
        gravar("1", [self.linha(func="7"), self.linha(func="8")], ["7", "8"], self.dia1, {})
        self.assertEqual(gravar("1", [], ["7"], self.dia8, {}), (0, 0, 1))  # o 8 não foi consultado: fica
        self.assertEqual(ConvocacaoExame.objects.filter(substituido_em__isnull=True).values_list("funcionario_codigo", flat=True).get(), "8")

    def test_previsto_do_mes_continua_contando_depois_de_realizado(self):
        from core.convocacao import gravar
        from core.exames import painel_convocacao
        gravar("1", [self.linha()], ["7"], self.dia1, {"COLEGIO CENTRO": "10"})
        Ficha.objects.create(empresa_codigo="1", sequencia_ficha="f1", funcionario_codigo="7", data_ficha=date(2026, 10, 15),
                             tipo_ficha="2", primeira_vez_visto=self.dia8, atualizado_em=self.dia8)
        ExameDaFicha.objects.create(empresa_codigo="1", sequencia_resultado="r1", sequencia_ficha="f1", data_ficha=date(2026, 10, 15),
                                    data_exame=date(2026, 10, 17), codigo_exame="CLINICO", primeira_vez_visto=self.dia8, atualizado_em=self.dia8)
        gravar("1", [self.linha(refazer="15/10/2027", pedido="15/10/2026")], ["7"], self.dia8, {"COLEGIO CENTRO": "10"})
        painel = painel_convocacao("1", date(2026, 10, 1))
        self.assertEqual(painel["indicadores"]["previstos"], 1)
        self.assertEqual(painel["indicadores"]["realizados"], 1)
        self.assertEqual(sorted(l["situacao"] for l in painel["linhas"]), ["A VENCER", "REALIZADO"])

    def test_monitoracao_pontual_nao_conta_como_exame_feito_na_convocacao(self):
        from core.convocacao import gravar
        from core.exames import painel_convocacao
        gravar("1", [self.linha()], ["7"], self.dia1, {"COLEGIO CENTRO": "10"})
        for seq, tipo in (("f6", "6"), ("f10", "10")):  # Monitoração pontual e Consulta: não são exame ocupacional
            Ficha.objects.create(empresa_codigo="1", sequencia_ficha=seq, funcionario_codigo="7", data_ficha=date(2026, 10, 15),
                                 tipo_ficha=tipo, primeira_vez_visto=self.dia8, atualizado_em=self.dia8)
            ExameDaFicha.objects.create(empresa_codigo="1", sequencia_resultado="r" + seq, sequencia_ficha=seq, data_ficha=date(2026, 10, 15),
                                        data_exame=date(2026, 10, 15), codigo_exame="CLINICO", primeira_vez_visto=self.dia8, atualizado_em=self.dia8)
        painel = painel_convocacao("1", date(2026, 10, 1))
        self.assertEqual((painel["indicadores"]["previstos"], painel["indicadores"]["realizados"]), (1, 0))
        Ficha.objects.filter(sequencia_ficha="f6").update(tipo_ficha="2")  # a mesma ficha como Periódico conta
        self.assertEqual(painel_convocacao("1", date(2026, 10, 1))["indicadores"]["realizados"], 1)

    def funcionarios(self, *itens):
        modulo, _ = Modulo.objects.get_or_create(codigo="193228", defaults={"nome": "Funcionários", "chave": "x"})
        for codigo, nome, situacao, nascimento, unidade in itens:
            Foto.objects.create(modulo=modulo, empresa_codigo="1", chave=codigo, hash="h", visto_desde=self.dia1, visto_ate=self.dia1,
                                dados={"CODIGO": codigo, "NOME": nome, "SITUACAO": situacao, "DATA_NASCIMENTO": nascimento,
                                       "CODIGOUNIDADE": unidade, "NOMEUNIDADE": "Colégio Centro", "DATA_ADMISSAO": "01/02/2026"})

    def test_convoca_so_ativos_e_pendentes_e_fecha_quem_saiu(self):
        from core.convocacao import encerrar_fora_da_convocacao, funcionarios_ativos, gravar
        from core.models import ConvocacaoExame
        self.funcionarios(("7", "Ana", "Ativo", "", "10"), ("8", "Bia", "Afastado", "", "10"), ("9", "Caio", "Pendente", "", "10"),
                          ("6", "Davi", "Férias", "", "10"))
        self.assertEqual(funcionarios_ativos("1"), ["7", "9"])
        gravar("1", [self.linha(func="7"), self.linha(func="8")], ["7", "8"], self.dia1, {})  # 8 ficou da época em que era convocado
        self.assertEqual(encerrar_fora_da_convocacao("1", funcionarios_ativos("1"), self.dia8), 1)
        self.assertEqual(list(ConvocacaoExame.objects.filter(substituido_em__isnull=True).values_list("funcionario_codigo", flat=True)), ["7"])
        self.assertEqual(encerrar_fora_da_convocacao("1", [], self.dia8), 0)  # cadastro vazio: não fecha nada

    def test_tela_exportacao_e_relatorio_das_unidades_listam_so_ate_o_fim_do_mes(self):
        from core.convocacao import gravar
        from core.envio_convocacao import funcionarios_do_relatorio
        from core.exames import painel_convocacao
        # 9: o SOC não informou "refazer em" (data calculada para 2027) - o SOC lista quem está sem data de qualquer mês
        gravar("1", [self.linha(func="7", refazer="20/10/2026"), self.linha(func="8", refazer="15/12/2026", pedido="15/12/2025"),
                     self.linha(func="9", refazer="", pedido="20/12/2026")],
               ["7", "8", "9"], self.dia1, {"COLEGIO CENTRO": "10"})
        mes = date(2026, 10, 1)
        self.assertEqual(len(painel_convocacao("1", mes)["linhas"]), 3)  # padrão: sem corte
        corte = painel_convocacao("1", mes, corta_no_mes=True)
        self.assertEqual(sorted(l["funcionario_codigo"] for l in corte["linhas"]), ["7", "9"])
        self.assertEqual(sum(sum(u["valores"]) for u in corte["calendario"]["unidades"]), 2)  # o calendário continua olhando à frente (6 meses; a data calculada de 2027 fica além)
        # relatório às unidades: o mesmo corte da tela (o de 15/12 fica de fora em outubro e entra em dezembro)
        self.assertEqual(sorted(f["funcionario_codigo"] for f in funcionarios_do_relatorio("1", "10", mes)), ["7", "9"])
        self.assertEqual(len(funcionarios_do_relatorio("1", "10", date(2026, 12, 1))), 3)
        entrar_como(self.client, "equipe")
        self.assertEqual(sorted(l["funcionario_codigo"] for l in self.client.get("/api/convocacao/1/?mes=2026-10").json()["linhas"]), ["7", "9"])

    def test_periodo_de_varios_meses(self):
        from core.convocacao import gravar
        from core.exames import painel_convocacao
        gravar("1", [self.linha(func="7", refazer="20/10/2026"), self.linha(func="8", refazer="15/12/2026", pedido="15/12/2025"),
                     self.linha(func="6", refazer="10/09/2026", pedido="10/09/2025")],
               ["7", "8", "6"], self.dia1, {"COLEGIO CENTRO": "10"})
        painel = painel_convocacao("1", date(2026, 10, 1), corta_no_mes=True, fim=date(2026, 12, 31))
        self.assertEqual((painel["inicio"], painel["fim"]), (date(2026, 10, 1), date(2026, 12, 31)))
        self.assertEqual(sorted(l["funcionario_codigo"] for l in painel["linhas"]), ["6", "7", "8"])
        situacoes = {l["funcionario_codigo"]: l["situacao"] for l in painel["linhas"]}
        self.assertEqual(situacoes["6"], "VENCIDO")  # venceu antes do início do período
        self.assertEqual((painel["indicadores"]["previstos"], painel["indicadores"]["vencidos_anteriores"]), (2, 1))
        self.assertEqual(painel["serie"][-1]["mes"], "2026-12")  # a série termina no mês do fim
        entrar_como(self.client, "equipe")
        r = self.client.get("/api/convocacao/1/?inicio=2026-10-01&fim=2026-12-31").json()
        self.assertEqual(sorted(l["funcionario_codigo"] for l in r["linhas"]), ["6", "7", "8"])
        self.assertEqual(self.client.get("/api/convocacao/1/?inicio=2026-12-01&fim=2026-10-01").status_code, 400)
        self.assertEqual(self.client.get("/api/convocacao/1/?inicio=2024-01-01&fim=2026-12-31").status_code, 400)
        self.assertEqual(self.client.get("/api/convocacao/?inicio=2026-10-01&fim=2026-12-31").status_code, 200)

    def test_rotulo_do_periodo_no_titulo_e_no_arquivo(self):
        from core.views import rotulo_periodo
        self.assertEqual(rotulo_periodo(date(2026, 10, 1), date(2026, 10, 31)), "10/2026")
        self.assertEqual(rotulo_periodo(date(2026, 10, 1), date(2026, 12, 31)), "01/10/2026 a 31/12/2026")
        self.assertEqual(rotulo_periodo(date(2026, 10, 1), date(2026, 12, 31), True), "2026-10-01_2026-12-31")

    def test_ajuste_da_data_pela_equipe_vale_ate_exame_novo_no_soc(self):
        from core.convocacao import encerrar_ajustes_superados, gravar
        from core.exames import painel_convocacao
        from core.models import AjusteConvocacao
        gravar("1", [self.linha(refazer="20/10/2024", pedido="20/10/2023")], ["7"], self.dia1, {})
        corpo = {"empresa": "1", "funcionario_codigo": "7", "codigo_exame": "CLINICO", "nova_data": "2026-11-15",
                 "motivo": "admissional", "observacao": "Admissional em 15/11/2025"}
        entrar_como(self.client, "cliente")
        self.assertEqual(self.client.post("/api/convocacao/ajustes/", corpo, content_type="application/json").status_code, 403)
        entrar_como(self.client, "equipe")
        self.assertEqual(self.client.post("/api/convocacao/ajustes/", {**corpo, "motivo": "outro", "observacao": ""},
                                          content_type="application/json").status_code, 400)
        self.assertEqual(self.client.post("/api/convocacao/ajustes/", corpo, content_type="application/json").status_code, 201)
        linha = painel_convocacao("1", date(2026, 10, 1))["linhas"][0]
        self.assertEqual((linha["refazer"], linha["situacao"], linha["ajuste"]["data_soc"]), (date(2026, 11, 15), "A VENCER", date(2024, 10, 20)))
        tela = self.client.get("/api/convocacao/1/?mes=2026-11").json()  # a tela só lista até o fim do mês escolhido
        self.assertTrue(tela["pode_ajustar"])
        self.assertEqual(tela["linhas"][0]["ajuste"]["motivo"], "Admissional como referência")
        # O SOC registra um exame novo: o ajuste termina e volta a valer a data do SOC
        gravar("1", [self.linha(refazer="20/09/2027", pedido="20/09/2026")], ["7"], self.dia8, {})
        self.assertEqual(encerrar_ajustes_superados("1", self.dia8), 1)
        linha = painel_convocacao("1", date(2026, 10, 1))["linhas"][0]
        self.assertEqual((linha["refazer"], linha["ajuste"]), (date(2027, 9, 20), None))
        self.assertEqual(AjusteConvocacao.objects.get().motivo_encerramento, "Exame mais novo registrado no SOC")

    def test_possivel_cadastro_duplicado_e_nao_e_duplicidade(self):
        from core.convocacao import gravar
        self.funcionarios(("7", "Ana Souza", "Ativo", "14/02/1985", "10"), ("70", "ana  souza", "Ativo", "14/02/1985", "10"),
                          ("8", "Bia Lima", "Ativo", "01/01/1990", "10"), ("80", "Bia Lima", "Ativo", "02/02/1991", "10"),
                          ("9", "Caio", "Ativo", "05/05/1980", "10"), ("90", "Caio", "Inativo", "05/05/1980", "10"))
        gravar("1", [self.linha(func="7"), self.linha(func="70")], ["7", "70"], self.dia1, {})
        entrar_como(self.client, "cliente")
        dup = self.client.get("/api/convocacao/1/?mes=2026-10").json()["duplicados"]
        self.assertEqual([(g["codigos"], [c["convocacoes"] for c in g["cadastros"]]) for g in dup], [("7,70", [1, 1])])
        self.assertEqual(self.client.post("/api/duplicidades/descartar/", {"empresa": "1", "chave": dup[0]["chave"], "codigos": "7,70"},
                                          content_type="application/json").status_code, 403)
        entrar_como(self.client, "equipe")
        self.client.post("/api/duplicidades/descartar/", {"empresa": "1", "chave": dup[0]["chave"], "codigos": "7,70"}, content_type="application/json")
        self.assertEqual(self.client.get("/api/convocacao/?mes=2026-10").json()["duplicados"], [])

    def test_vidas_por_situacao_e_filtro(self):
        from core.models import Empresa
        Empresa.objects.create(codigo="2", nome="Cliente B")
        self.funcionarios(("7", "Ana", "Ativo", "", "10"), ("8", "Bia", "Afastado", "", "10"), ("9", "Caio", "Inativo", "", "10"),
                          ("6", "Davi", "Férias", "", "10"))
        entrar_como(self.client, "equipe")
        todas = self.client.get("/api/vidas/?inicio=2026-01-01&fim=2026-10-31").json()
        self.assertEqual((todas["indicadores"]["vidas"], todas["indicadores"]["admitidos"], todas["agrupamento"]), (3, 4, "empresa"))
        self.assertEqual(todas["indicadores"]["por_situacao"], {"Ativo": 1, "Afastado": 1, "Férias": 1, "Pendente": 0, "Inativo": 1})
        so_ativos = self.client.get("/api/vidas/?empresa=1&situacoes=Ativo&inicio=2026-01-01&fim=2026-10-31").json()
        self.assertEqual((so_ativos["indicadores"]["vidas"], so_ativos["agrupamento"], so_ativos["linhas"][0]["nome"]), (1, "unidade", "Colégio Centro"))

    def test_todas_as_empresas_soma_e_mostra_a_empresa_de_cada_linha(self):
        from core.convocacao import gravar
        from core.models import Empresa
        Empresa.objects.create(codigo="2", nome="Cliente B")
        gravar("1", [self.linha()], ["7"], self.dia1, {})
        gravar("2", [{**self.linha(func="9"), "CODIGOEMPRESA": "2"}], ["9"], self.dia1, {})
        entrar_como(self.client, "equipe")
        todas = self.client.get("/api/convocacao/?mes=2026-10").json()
        self.assertEqual((todas["indicadores"]["previstos"], todas["pode_exportar"]), (2, False))
        self.assertEqual((todas["indicadores"]["previstos_funcionarios"], todas["indicadores"]["nao_realizados_funcionarios"]), (2, 2))
        self.assertEqual(sorted(l["empresa"] for l in todas["linhas"]), ["Cliente A", "Cliente B"])
        self.assertEqual(sorted(u["unidade"] for u in todas["calendario"]["unidades"]), ["Cliente A", "Cliente B"])
        entrar_como(self.client, "cliente")  # o cliente só vê a própria empresa
        self.assertEqual([l["empresa"] for l in self.client.get("/api/convocacao/?mes=2026-10").json()["linhas"]], ["Cliente A"])

    def test_exportacao_so_para_a_equipe(self):
        from unittest import mock
        from core.convocacao import gravar
        gravar("1", [self.linha()], ["7"], self.dia1, {})
        entrar_como(self.client, "cliente")
        self.assertTrue(self.client.get("/api/convocacao/1/").status_code == 200)
        self.assertFalse(self.client.get("/api/convocacao/1/").json()["pode_exportar"])
        self.assertEqual(self.client.get("/api/convocacao/1/exportar/?formato=xlsx").status_code, 403)
        entrar_como(self.client, "equipe")
        with mock.patch("core.views.cpfs_da_empresa", return_value={"7": "111.222.333-44"}):
            resposta = self.client.get("/api/convocacao/1/exportar/?formato=xlsx&mes=2026-10")
        self.assertEqual(resposta.status_code, 200)
        self.assertTrue(resposta["Content-Disposition"].endswith('.xlsx"'))
        with mock.patch("core.views.cpfs_da_empresa", return_value={}):
            self.assertEqual(self.client.get("/api/convocacao/1/exportar/?formato=pdf&mes=2026-10")["Content-Type"], "application/pdf")

    def gravar_clinicos_e_complementares(self):
        """7: clínico + hemograma; 8: só clínico; 9: só hemograma (não entra no relatório)."""
        from core.convocacao import gravar
        hemograma = {"EXAME": "Hemograma"}
        linhas = [self.linha(func="7", NOME="Ana"), self.linha(func="7", exame="0693", NOME="Ana", **hemograma),
                  self.linha(func="8", NOME="Bia"), self.linha(func="9", exame="0693", NOME="Caio", **hemograma)]
        gravar("1", linhas, ["7", "8", "9"], self.dia1, {"COLEGIO CENTRO": "10"})

    def test_tela_de_convocacao_mostra_so_o_exame_clinico(self):
        from core.exames import painel_convocacao
        from core.models import ConvocacaoExame
        self.gravar_clinicos_e_complementares()
        self.assertEqual(ConvocacaoExame.objects.count(), 4)  # o banco guarda todos os exames
        painel = painel_convocacao("1", date(2026, 10, 1))
        self.assertEqual({l["codigo_exame"] for l in painel["linhas"]}, {"CLINICO"})
        self.assertEqual((painel["indicadores"]["previstos"], painel["indicadores"]["previstos_funcionarios"]), (2, 2))
        self.assertEqual(len(painel_convocacao("1", date(2026, 10, 1), so_clinicos=False)["linhas"]), 4)

    def test_relatorio_da_unidade_classifica_o_tipo_de_exame(self):
        from core.envio_convocacao import funcionarios_do_relatorio, unidades_da_empresa
        self.gravar_clinicos_e_complementares()
        self.assertEqual(unidades_da_empresa("1"), [{"codigo": "10", "nome": "colegio centro", "cnpj": "1/0001"}])
        relatorio = funcionarios_do_relatorio("1", "10", date(2026, 10, 1))
        self.assertEqual([(f["nome"], f["tipo"]) for f in relatorio],
                         [("Ana", "Exames clínicos + complementares"), ("Bia", "Exame clínico")])
        # Só até o fim do mês escolhido (como a tela e a exportação): o exame de outubro não entra olhando de agosto
        self.assertEqual(len(funcionarios_do_relatorio("1", "10", date(2026, 8, 1))), 0)
        # Quem já fez o clínico sai da lista
        Ficha.objects.create(empresa_codigo="1", sequencia_ficha="f1", funcionario_codigo="8", data_ficha=date(2026, 10, 5),
                             tipo_ficha="2", primeira_vez_visto=self.dia8, atualizado_em=self.dia8)
        ExameDaFicha.objects.create(empresa_codigo="1", sequencia_resultado="r1", sequencia_ficha="f1", data_ficha=date(2026, 10, 5),
                                    codigo_exame="CLINICO", primeira_vez_visto=self.dia8, atualizado_em=self.dia8)
        self.assertEqual([f["nome"] for f in funcionarios_do_relatorio("1", "10", date(2026, 10, 1))], ["Ana"])

    def test_envio_por_email_so_equipe_e_so_com_email_configurado(self):
        from unittest import mock
        from django.core import mail
        from django.test import override_settings
        from core.models import EnvioConvocacao
        # Parte de "sem e-mail configurado", mesmo que o .env de quem roda o teste tenha SMTP
        self.enterContext(override_settings(MAILERS={"default": {"BACKEND": "django.core.mail.backends.console.EmailBackend"}}))
        self.gravar_clinicos_e_complementares()
        corpo = {"empresa": "1", "unidade": "10", "mes": "2026-10", "destinatarios": "diretor@escola.org.br",
                 "assunto": "Convocação", "corpo": "Segue a lista."}
        entrar_como(self.client, "cliente")
        self.assertEqual(self.client.get("/api/envio-convocacao/?empresa=1").status_code, 403)
        self.assertEqual(self.client.post("/api/envio-convocacao/enviar/", corpo, content_type="application/json").status_code, 403)
        entrar_como(self.client, "equipe")
        tela = self.client.get("/api/envio-convocacao/?empresa=1&unidade=10&mes=2026-10").json()
        self.assertFalse(tela["configurado"])
        self.assertEqual([f["tipo"] for f in tela["escolhidas"][0]["funcionarios"]], ["Exames clínicos + complementares", "Exame clínico"])
        self.assertNotIn("cpf", str(tela).lower())
        with mock.patch("core.views.cpfs_da_empresa", return_value={"7": "11122233344"}):
            pdf = self.client.get("/api/envio-convocacao/pdf/?empresa=1&unidade=10&mes=2026-10")
            self.assertEqual(pdf["Content-Type"], "application/pdf")
            self.assertEqual(self.client.post("/api/envio-convocacao/enviar/", corpo, content_type="application/json").status_code, 503)
            mailers = {"default": {"BACKEND": "django.core.mail.backends.locmem.EmailBackend"},
                       "convocacao": {"BACKEND": "django.core.mail.backends.locmem.EmailBackend"}}
            with override_settings(MAILERS=mailers, CONVOCACAO_EMAIL_REMETENTE="sst@exemplo.com.br"):
                errado = self.client.post("/api/envio-convocacao/enviar/", {**corpo, "destinatarios": "diretor@"}, content_type="application/json")
                self.assertEqual(errado.status_code, 400)
                ok = self.client.post("/api/envio-convocacao/enviar/", corpo, content_type="application/json")
        self.assertEqual((ok.status_code, ok.json()["funcionarios"]), (200, 2))
        self.assertEqual((mail.outbox[-1].from_email, mail.outbox[-1].to), ("sst@exemplo.com.br", ["diretor@escola.org.br"]))
        self.assertEqual(mail.outbox[-1].attachments[0][2], "application/pdf")
        registro = EnvioConvocacao.objects.get()
        self.assertEqual((registro.sucesso, registro.funcionarios, registro.unidade_nome), (True, 2, "colegio centro"))

    def test_contatos_da_unidade_preenchem_a_tela_e_o_envio_leva_um_anexo_por_unidade(self):
        from unittest import mock
        from django.core import mail
        from django.test import override_settings
        from core.models import ConvocacaoExame, EnvioConvocacao
        self.gravar_clinicos_e_complementares()
        # Segunda unidade com um funcionário pendente
        ConvocacaoExame.objects.create(
            empresa_codigo="1", funcionario_codigo="9", codigo_exame="CLINICO", nome_exame="Exame clínico", nome_funcionario="Caio",
            unidade_nome="colegio norte", unidade_codigo="11", cnpj_unidade="1/0002", refazer=date(2026, 10, 20),
            visto_desde=self.dia8, visto_ate=self.dia8)
        entrar_como(self.client, "equipe")
        # Vincula o mesmo e-mail às duas unidades (sem duplicar) e outro só à primeira
        for corpo in ({"unidades": ["10", "11"], "email": "Diretor@Escola.org.br"}, {"unidades": ["10"], "email": "diretor@escola.org.br"},
                      {"unidades": ["10"], "email": "secretaria@escola.org.br"}):
            r = self.client.post("/api/envio-convocacao/contatos/", {"empresa": "1", **corpo}, content_type="application/json")
            self.assertEqual(r.status_code, 201)
        self.assertEqual(self.client.post("/api/envio-convocacao/contatos/", {"empresa": "1", "unidades": ["99"], "email": "a@b.com"},
                                          content_type="application/json").status_code, 400)
        tela = self.client.get("/api/envio-convocacao/?empresa=1&unidades=10,11&mes=2026-10").json()
        emails = {u["codigo"]: [c["email"] for c in u["emails"]] for u in tela["escolhidas"]}
        self.assertEqual(emails, {"10": ["diretor@escola.org.br", "secretaria@escola.org.br"], "11": ["diretor@escola.org.br"]})
        self.assertEqual([len(u["funcionarios"]) for u in tela["escolhidas"]], [2, 1])
        mailers = {"default": {"BACKEND": "django.core.mail.backends.locmem.EmailBackend"},
                   "convocacao": {"BACKEND": "django.core.mail.backends.locmem.EmailBackend"}}
        corpo = {"empresa": "1", "unidades": ["10", "11"], "mes": "2026-10", "destinatarios": "diretor@escola.org.br",
                 "assunto": "Convocação", "corpo": "Segue."}
        with mock.patch("core.views.cpfs_da_empresa", return_value={}), \
                override_settings(MAILERS=mailers, CONVOCACAO_EMAIL_REMETENTE="sst@exemplo.com.br"):
            ok = self.client.post("/api/envio-convocacao/enviar/", corpo, content_type="application/json")
        self.assertEqual((ok.status_code, ok.json()["anexos"], ok.json()["funcionarios"]), (200, 2, 3))
        self.assertEqual((len(mail.outbox[-1].attachments), len(mail.outbox)), (2, 1))
        self.assertEqual(EnvioConvocacao.objects.filter(sucesso=True).count(), 2)
        # Remover o vínculo
        contato = tela["escolhidas"][1]["emails"][0]["id"]
        self.assertEqual(self.client.delete(f"/api/envio-convocacao/contatos/{contato}/").status_code, 204)
        self.assertEqual(self.client.get("/api/envio-convocacao/?empresa=1").json()["unidades"][1]["emails"], [])

    def cenario_in_company(self):
        """Ana: clínico + hemograma; Bia: só clínico; Caio: só hemograma (não conta). Unidade 10. Davi: só clínico, na unidade 11."""
        from core.convocacao import gravar
        self.gravar_clinicos_e_complementares()
        gravar("1", [self.linha(func="6", NOME="Davi", UNIDADE="colegio norte")], ["6"], self.dia1, {"COLEGIO NORTE": "11"})
        self.funcionarios(("7", "Ana", "Ativo", "", "10"), ("8", "Bia", "Ativo", "", "10"), ("9", "Caio", "Ativo", "", "10"),
                          ("6", "Davi", "Ativo", "", "11"))

    def test_in_company_resumo_conta_clinicos_e_so_clinico_no_periodo(self):
        self.cenario_in_company()
        entrar_como(self.client, "cliente")
        self.assertEqual(self.client.get("/api/in-company/?inicio=2026-10-01&fim=2026-10-31").status_code, 403)
        entrar_como(self.client, "equipe")
        self.assertEqual(self.client.get("/api/in-company/").status_code, 400)  # o período é sempre escolhido
        r = self.client.get("/api/in-company/?inicio=2026-10-01&fim=2026-10-31").json()
        self.assertEqual((r["totais"]["clinicos"], r["totais"]["so_clinico"], r["totais"]["unidades"], r["limite"]), (3, 2, 2, 30))
        empresa = r["empresas"][0]
        self.assertEqual((empresa["codigo"], empresa["clinicos"], empresa["so_clinico"]), ("1", 3, 2))
        self.assertEqual([(u["codigo"], u["clinicos"], u["so_clinico"]) for u in empresa["unidades"]], [("10", 2, 1), ("11", 1, 1)])
        # Filtro por unidade refaz os totais; fora do período não entra nada
        so_11 = self.client.get("/api/in-company/?empresa=1&unidade=11&inicio=2026-10-01&fim=2026-10-31").json()
        self.assertEqual((so_11["totais"]["clinicos"], so_11["totais"]["unidades"]), (1, 1))
        self.assertEqual(self.client.get("/api/in-company/?empresa=1&unidade=99&inicio=2026-10-01&fim=2026-10-31").json()["empresas"], [])
        self.assertEqual(self.client.get("/api/in-company/?empresa=1&inicio=2026-12-01&fim=2026-12-31").json()["empresas"], [])
        unidades = self.client.get("/api/in-company/unidades/?empresa=1").json()["unidades"]
        self.assertEqual([(u["codigo"], u["so_clinico"]) for u in unidades], [("10", 1), ("11", 1)])

    def test_in_company_marca_varias_unidades_e_filtra_por_empresa_e_unidade(self):
        from core.models import Prestador
        self.cenario_in_company()
        Prestador.objects.create(codigo="900", nome="Clínica Polimédica", cidade="Porto Alegre", uf="RS")
        entrar_como(self.client, "equipe")
        self.assertEqual(self.client.get("/api/in-company/prestadores/").json()["prestadores"][0]["codigo"], "900")
        dados = {"empresa": "1", "unidades": ["10", "11"], "data": "2099-01-15", "prestador_codigo": "900", "observacao": "Quadra coberta"}
        self.assertEqual(self.client.post("/api/in-company/atendimentos/", {**dados, "unidades": ["10", "99"]}, content_type="application/json").status_code, 400)
        self.assertEqual(self.client.post("/api/in-company/atendimentos/", {**dados, "unidades": []}, content_type="application/json").status_code, 400)
        criados = self.client.post("/api/in-company/atendimentos/", dados, content_type="application/json")
        self.assertEqual(criados.status_code, 201)
        self.assertEqual([(a["unidade_nome"], a["prestador"], a["situacao"]) for a in criados.json()["atendimentos"]],
                         [("colegio centro", "Clínica Polimédica", "Marcado"), ("colegio norte", "Clínica Polimédica", "Marcado")])
        todos = self.client.get("/api/in-company/atendimentos/").json()["atendimentos"]
        self.assertEqual(sorted((a["unidade"], a["atendiveis"]) for a in todos), [("10", 1), ("11", 1)])
        so_11 = self.client.get("/api/in-company/atendimentos/?empresa=1&unidade=11").json()["atendimentos"]
        self.assertEqual([a["unidade"] for a in so_11], ["11"])
        self.assertEqual(self.client.get("/api/in-company/atendimentos/?empresa=1&unidade=10&prestador=Outra").json()["atendimentos"], [])
        painel = self.client.get("/api/in-company/painel/?empresa=1").json()
        self.assertEqual((painel["totais"]["marcados"], painel["totais"]["unidades"], painel["totais"]["clinicas"], painel["totais"]["realizados"]), (2, 2, 1, 0))
        clinica = painel["clinicas"][0]
        self.assertEqual((clinica["clinica"], clinica["atendimentos"], clinica["unidades"], clinica["pendentes"]), ("Clínica Polimédica", 2, 2, 2))
        self.assertEqual(self.client.get("/api/in-company/painel/?empresa=1&unidade=11").json()["totais"]["marcados"], 1)
        # Cancelar guarda quem e quando; some das listas
        self.assertEqual(self.client.delete(f"/api/in-company/atendimentos/{todos[0]['id']}/").status_code, 204)
        self.assertEqual(len(self.client.get("/api/in-company/atendimentos/").json()["atendimentos"]), 1)

    def test_in_company_relatorio_realizados_pendentes_ou_ambos(self):
        from core import incompany
        from core.models import AtendimentoInCompany, ExameDaFicha, Ficha
        self.cenario_in_company()
        entrar_como(self.client, "equipe")
        # O atendimento é marcado antes: depois das fichas a unidade ficaria sem pendência
        criado = self.client.post("/api/in-company/atendimentos/", {"empresa": "1", "unidades": ["10"], "data": "2026-10-05",
                                  "prestador_nome": "Clínica fora do SOC"}, content_type="application/json").json()["atendimentos"][0]
        # Ana teve a ficha aberta sem exame; Bia fez o exame clínico no dia do atendimento (que já passou)
        for seq, func, feito in (("f1", "7", None), ("f2", "8", date(2026, 10, 5))):
            Ficha.objects.create(empresa_codigo="1", sequencia_ficha=seq, funcionario_codigo=func, data_ficha=date(2026, 10, 5),
                                 tipo_ficha="2", primeira_vez_visto=self.dia8, atualizado_em=self.dia8)
            ExameDaFicha.objects.create(empresa_codigo="1", sequencia_resultado="r" + seq, sequencia_ficha=seq, data_ficha=date(2026, 10, 5),
                                        data_exame=feito, codigo_exame="CLINICO", nome_exame="Exame clínico",
                                        primeira_vez_visto=self.dia8, atualizado_em=self.dia8)
        self.assertEqual(criado["situacao"], "Realizado")
        a = self.client.get("/api/in-company/atendimentos/?empresa=1&unidade=10").json()["atendimentos"][0]
        self.assertEqual((a["atendidos"], a["sem_exame"]), (1, 1))  # Bia fez o exame; Ana só abriu a ficha
        # O relatório separa quem fez, quem abriu ficha sem exame e quem ainda está pendente
        bloco = incompany.bloco_do_relatorio(AtendimentoInCompany.objects.get(id=criado["id"]), "Cliente A")
        self.assertEqual(([f["nome"] for f in bloco["realizados"]], [f["nome"] for f in bloco["sem_exame"]]), (["Bia"], ["Ana"]))
        for conteudo in ("realizados", "pendentes", "ambos"):
            r = self.client.get(f"/api/in-company/relatorio/?atendimento={criado['id']}&conteudo={conteudo}")
            self.assertEqual((r.status_code, r["Content-Type"]), (200, "application/pdf"))
            self.assertIn(conteudo, r["Content-Disposition"])
        self.assertEqual(self.client.get(f"/api/in-company/relatorio/?atendimento={criado['id']}&conteudo=outro").status_code, 400)
        por_filtro = self.client.get("/api/in-company/relatorio/?empresa=1&unidade=10&prestador=Clínica fora do SOC&inicio=2026-10-01&fim=2026-10-31&conteudo=realizados")
        self.assertEqual(por_filtro.status_code, 200)
        self.assertEqual(self.client.get("/api/in-company/relatorio/?empresa=1&conteudo=ambos").status_code, 200)  # as datas são opcionais
        self.assertEqual(self.client.get("/api/in-company/relatorio/?empresa=1&unidade=11&inicio=2026-10-01&fim=2026-10-31").status_code, 400)  # nada marcado na 11

    def test_in_company_lista_de_atendimento_de_varias_unidades_traz_so_quem_nao_tem_complementar(self):
        from unittest import mock
        from core import incompany
        self.cenario_in_company()
        entrar_como(self.client, "equipe")
        with mock.patch("core.views_incompany.cpfs_da_empresa", return_value={"8": "11122233344"}):
            r = self.client.get("/api/in-company/lista/?empresa=1&unidades=10,11&inicio=2026-10-01&fim=2026-10-31")
            sem = self.client.get("/api/in-company/lista/?empresa=1&unidades=99&inicio=2026-10-01&fim=2026-10-31")
            nenhuma = self.client.get("/api/in-company/lista/?empresa=1")
        self.assertEqual((r.status_code, r["Content-Type"]), (200, "application/pdf"))
        self.assertEqual((sem.status_code, nenhuma.status_code), (400, 400))
        self.assertEqual([f["nome"] for f in incompany.elegiveis("1", "10")], ["Bia"])  # Ana tem hemograma; Caio não tem clínico

    def test_prestadores_do_soc_sao_gravados_sem_dados_sensiveis(self):
        from core.models import Prestador
        from core.prestadores import gravar_prestadores
        registros = [{"codigoPrestador": 900, "nomePrestador": "Clínica Polimédica", "razaoSocial": "Polimédica LTDA", "cidade": "Porto Alegre",
                      "estado": "rs", "cnpj": "00.000.000/0001-00", "chavePix": "x"}, {"codigoPrestador": "", "nomePrestador": "Sem código"}]
        self.assertEqual(gravar_prestadores(registros), 1)
        self.assertEqual(gravar_prestadores(registros), 1)  # rodar de novo atualiza, não duplica
        p = Prestador.objects.get()
        self.assertEqual((p.codigo, p.nome, p.uf), ("900", "Clínica Polimédica", "RS"))
        self.assertFalse(any(c.name in ("cnpj", "chave_pix", "email") for c in Prestador._meta.fields))


class ExamesTelaTests(TestCase):

    def setUp(self):
        from django.contrib.auth.models import User
        from core.models import Empresa, PerfilAcesso, Unidade
        agora = datetime(2026, 9, 1, tzinfo=tz.utc)
        Empresa.objects.create(codigo="1", nome="Cliente A")
        u10 = Unidade.objects.create(empresa_codigo="1", codigo="10", nome="Colégio Centro", nome_busca="COLEGIO CENTRO")
        Unidade.objects.create(empresa_codigo="1", codigo="11", nome="Colégio Norte", nome_busca="COLEGIO NORTE")
        modulo = Modulo.objects.create(nome="Funcionários", codigo="193228", chave="x")
        for func, unidade, setor in (("7", "10", "Limpeza"), ("8", "11", "Docentes")):
            Foto.objects.create(modulo=modulo, empresa_codigo="1", chave=func, hash="h", visto_desde=agora, visto_ate=agora,
                                dados={"CODIGO": func, "CODIGOUNIDADE": unidade, "NOMESETOR": setor})
            Ficha.objects.create(empresa_codigo="1", sequencia_ficha="f" + func, funcionario_codigo=func, tipo_ficha="2",
                                 data_ficha=date(2026, 8, 1), primeira_vez_visto=agora, atualizado_em=agora)
            ExameDaFicha.objects.create(empresa_codigo="1", sequencia_resultado="r" + func, sequencia_ficha="f" + func,
                                        data_ficha=date(2026, 8, 1), codigo_exame="CLINICO", nome_exame="Exame clínico",
                                        primeira_vez_visto=agora, atualizado_em=agora)
        diretor = User.objects.create_user("diretor", password="x")
        PerfilAcesso.objects.create(usuario=diretor, telas=TELAS_ANTIGAS).unidades.add(u10)
        equipe = User.objects.create_user("equipe", password="x")
        PerfilAcesso.objects.create(usuario=equipe, todas_empresas=True, telas=TELAS_ANTIGAS)

    def exames(self, usuario, consulta):
        entrar_como(self.client, usuario)
        return self.client.get("/api/exames/?inicio=2026-01-01&fim=2026-09-30" + consulta)

    def test_agrupa_por_empresa_unidade_e_setor(self):
        dados = self.exames("equipe", "").json()
        self.assertEqual([(g["nome"], g["exames"]) for g in dados["ranking"]["empresa"]], [("Cliente A", 2)])
        self.assertEqual(sorted(g["nome"] for g in dados["ranking"]["unidade"]), ["Colégio Centro", "Colégio Norte"])
        self.assertEqual(dados["por_tipo"], [{"tipo": "Periódico", "qtd": 2}])

    def test_filtro_por_unidade(self):
        dados = self.exames("equipe", "&empresa=1&unidade=11").json()
        self.assertEqual((dados["indicadores"]["atendimentos"], dados["filtro"]["unidade"]["nome"]), (1, "Colégio Norte"))
        self.assertEqual([g["nome"] for g in dados["ranking"]["setor"]], ["Docentes"])

    def test_so_ficha_ocupacional_gera_pendencia(self):
        from core.models import Documento, ParecerFicha
        agora = datetime(2026, 9, 1, tzinfo=tz.utc)
        base = dict(empresa_codigo="1", primeira_vez_visto=agora, atualizado_em=agora)
        Ficha.objects.all().delete()
        ExameDaFicha.objects.all().delete()

        def ficha(seq, tipo, com_exame=False, parecer=None):
            Ficha.objects.create(sequencia_ficha=seq, funcionario_codigo="7", tipo_ficha=tipo, data_ficha=date(2026, 8, 1), **base)
            if com_exame:
                ExameDaFicha.objects.create(sequencia_resultado="r" + seq, sequencia_ficha=seq, data_ficha=date(2026, 8, 1),
                                            data_exame=date(2026, 8, 1), nome_exame="Exame clínico", **base)
            if parecer:
                ParecerFicha.objects.create(sequencia_ficha=seq, data_ficha=date(2026, 8, 1), parecer=parecer, **base)

        for tipo in ("1", "2", "3", "4", "5"):  # ocupacionais sem exame: todas pendentes
            ficha("o" + tipo, tipo)
        for tipo in ("6", "13", "21", "99", ""):  # monitoração pontual, licença, fora da tabela, desconhecido e vazio: não cobram
            ficha("n" + tipo, tipo)
        ficha("consulta", "10", com_exame=True)  # sem parecer e com ASO anexado com tipo errado
        Documento.objects.create(codigo_arquivo="a1", tipo_ged="12", conteudo_arquivo="ASO", sequencia_ficha="consulta",
                                 data_upload=date(2026, 8, 2), **base)
        ficha("lancado", "14", com_exame=True, parecer="Apto para Função")  # parecer lançado continua contando

        dados = self.exames("equipe", "").json()
        ind = dados["indicadores"]
        self.assertEqual((ind["atendimentos"], ind["exames"], ind["lancados"]), (12, 2, 1))
        self.assertEqual((ind["pendentes"], ind["nao_realizados"]), (0, 5))
        grupo = dados["ranking"]["empresa"][0]
        self.assertEqual((grupo["atendimentos"], grupo["Apto"], grupo["Pendente"], grupo["Exame não realizado"], grupo["tipo_errado"]),
                         (12, 1, 0, 5, 0))
        self.assertEqual({p["parecer"]: p["qtd"] for p in dados["pareceres"] if p["qtd"]}, {"Apto": 1, "Exame não realizado": 5})
        self.assertEqual(sorted(p["ficha"] for p in dados["pendencias"]["linhas"]), ["o1", "o2", "o3", "o4", "o5"])
        self.assertEqual((dados["pendencias"]["total"], dados["pendencias"]["resumo"]),
                         (5, [{"pendencia": "Ficha aberta sem exame realizado", "qtd": 5}]))
        self.assertIn({"tipo": "Monitoração pontual", "qtd": 1}, dados["por_tipo"])

    def test_ficha_removida_no_soc_sai_das_pendencias_e_volta_se_reaparecer(self):
        agora = datetime(2026, 9, 1, tzinfo=tz.utc)
        base = dict(empresa_codigo="1", primeira_vez_visto=agora, atualizado_em=agora)
        Ficha.objects.all().delete()
        ExameDaFicha.objects.all().delete()
        for seq in ("a", "b", "c"):  # ocupacionais sem exame: as três são pendências
            Ficha.objects.create(sequencia_ficha=seq, funcionario_codigo="7", tipo_ficha="2", data_ficha=date(2026, 8, 1), **base)

        def painel():
            dados = self.exames("equipe", "").json()
            return (dados["indicadores"]["atendimentos"], dados["pendencias"]["total"],
                    sorted(p["ficha"] for p in dados["pendencias"]["linhas"]))

        self.assertEqual(painel(), (3, 3, ["a", "b", "c"]))
        Ficha.objects.filter(sequencia_ficha="b").update(removido_no_soc=agora)  # excluída no SOC e já marcada pela sincronização
        self.assertEqual(painel(), (2, 2, ["a", "c"]))
        Ficha.objects.filter(sequencia_ficha="b").update(removido_no_soc=None)  # reapareceu numa nova leitura
        self.assertEqual(painel(), (3, 3, ["a", "b", "c"]))

    def test_situacao_do_atendimento_pelo_parecer_e_pelo_socged(self):
        from core.models import Documento, ParecerFicha
        agora = datetime(2026, 9, 1, tzinfo=tz.utc)
        # f7: exame feito, parecer pendente, ASO anexado como Ficha Clínica (o termo de aceite não conta)
        ExameDaFicha.objects.filter(sequencia_ficha="f7").update(data_exame=date(2026, 8, 1))
        ParecerFicha.objects.create(empresa_codigo="1", sequencia_ficha="f7", funcionario_codigo="7", data_ficha=date(2026, 8, 1),
                                    parecer="Pendente", primeira_vez_visto=agora, atualizado_em=agora)
        for arquivo, tipo, conteudo in (("a1", "12", "FICHA"), ("a2", "12", "ASO"), ("a3", "25", "TERMO")):
            Documento.objects.create(empresa_codigo="1", codigo_arquivo=arquivo, tipo_ged=tipo, conteudo_arquivo=conteudo,
                                     sequencia_ficha="f7", data_upload=date(2026, 8, 2), primeira_vez_visto=agora, atualizado_em=agora)
        # f8: ficha aberta, exame sem data de realização
        dados = self.exames("equipe", "").json()
        self.assertEqual((dados["indicadores"]["pendentes"], dados["indicadores"]["nao_realizados"]), (1, 1))
        unidades = {g["nome"]: (g["Pendente"], g["Exame não realizado"], g["tipo_errado"]) for g in dados["ranking"]["unidade"]}
        self.assertEqual(unidades, {"Colégio Centro": (1, 0, 1), "Colégio Norte": (0, 1, 0)})
        self.assertEqual([(p["ficha"], p["pendencia"]) for p in dados["pendencias"]["linhas"]],
                         [("f7", "ASO anexado com tipo errado"), ("f8", "Ficha aberta sem exame realizado")])
        # Parecer lançado: sai das pendências
        ParecerFicha.objects.filter(sequencia_ficha="f7").update(parecer="Apto para Função")
        dados = self.exames("equipe", "").json()
        self.assertEqual((dados["indicadores"]["lancados"], dados["indicadores"]["aptos_pct"]), (1, 100.0))

    def test_pendencia_pelo_socged(self):
        from core.exames import pendencia_pelo_ged, situacao_do_parecer
        self.assertEqual(pendencia_pelo_ged([("12", "FICHA"), ("8", "ASO")]), "aso_anexado")
        self.assertEqual(pendencia_pelo_ged([("12", "FICHA"), ("24", "OUTRO")]), "provavel_tipo_errado")
        self.assertEqual(pendencia_pelo_ged([("12", "FICHA"), ("24", "PEDIDO")]), "sem_aso")
        self.assertEqual([situacao_do_parecer(p) for p in ("Apto para Função", "Inapto para Função", "Pendente", "")],
                         ["Apto", "Inapto", "Pendente", "Pendente"])

    def test_conteudo_do_arquivo_do_socged(self):
        from core.registros import conteudo_do_arquivo
        nomes = {"CAROLINA ARAUJO ALVES - ASO.pdf": "ASO", "Vitoria Prado Macedo- ASOO.pdf": "ASO",
                 "ASO_Tais_Ay_22042026.pdf": "ASO", "Ficha_Clinica_Carolina_Araujo__23042026.pdf": "FICHA",
                 "Pedido_de_Exame_Maria_Silva_11052026.pdf": "PEDIDO", "Termo_de_Aceite_Joao_24062026.pdf": "TERMO",
                 "MARILENE ROCHA DOS REIS.pdf": "OUTRO", "MARILEN BARROS DOS REIS.pdf": "OUTRO", "": ""}
        self.assertEqual({n: conteudo_do_arquivo(n) for n in nomes}, nomes)

    def test_diretor_nao_ve_outra_unidade(self):
        self.assertEqual(self.exames("diretor", "&empresa=1&unidade=11").status_code, 404)
        self.assertEqual(self.exames("diretor", "&empresa=1").json()["indicadores"]["atendimentos"], 1)


class LancamentoEstoqueTests(TestCase):

    def linha(self, data="02/06/2026", tipo="2", qtd="256", rowid="abc"):
        return {"campo_codigo_empresa": "573623", "campo_codigo_unidade": "16", "campo_nome_unidade": "COLÉGIO UX9",
                "campo_codigo_item": "11", "campo_nome_item": " RESPIRADOR PFF2 ", "campo_ca_epi": "4115", "campo_tamanho_ca": "M",
                "campo_quantidade": qtd, "campo_data": data, "tipo": tipo, "campo_observacao": "entregue a Fulano",
                "campo_valor_unitario": "1.234,50", "campo_valor_total": "0,00", "campo_nota_fiscal": "",
                "campo_tipo_por_extenso": "Saída de estoque" if tipo == "2" else "Entrada de estoque",
                "campo_rowid_criptografado": rowid}

    def test_converte_a_linha_da_tela_sem_a_observacao(self):
        from decimal import Decimal
        from core.robo.gravacao import converter_lancamento
        l = converter_lancamento(self.linha(), "EPI", datetime(2026, 10, 6, tzinfo=tz.utc))
        self.assertEqual((l.movimento, l.quantidade, l.data, l.item_nome, l.valor_unitario, l.unidade_codigo),
                         ("SAIDA", 256, date(2026, 6, 2), "RESPIRADOR PFF2", Decimal("1234.50"), "16"))
        self.assertFalse(any("Fulano" in str(v) for v in vars(l).values()))
        self.assertEqual(converter_lancamento(self.linha(tipo="1"), "EPI", datetime(2026, 10, 6, tzinfo=tz.utc)).movimento, "ENTRADA")

    def test_nova_busca_substitui_so_o_periodo_buscado(self):
        from core.models import LancamentoEstoque
        from core.robo.gravacao import gravar_lancamentos
        agora = datetime(2026, 10, 6, tzinfo=tz.utc)
        gravar_lancamentos("573623", "EPI", date(2025, 1, 1), date(2026, 10, 6),
                           [self.linha("02/03/2026"), self.linha("02/06/2026")], agora)
        # A rotina diária relê só os últimos 90 dias: o lançamento de junho foi apagado no SOC
        self.assertEqual(gravar_lancamentos("573623", "EPI", date(2026, 7, 8), date(2026, 10, 6), [], agora), (0, 0))
        gravar_lancamentos("573623", "EPI", date(2026, 5, 1), date(2026, 10, 6), [self.linha("05/09/2026", qtd="3")], agora)
        self.assertEqual(sorted(LancamentoEstoque.objects.values_list("data", "quantidade")),
                         [(date(2026, 3, 2), 256), (date(2026, 9, 5), 3)])

    def test_adocao_do_estoque_usa_os_lancamentos(self):
        from core.adocao import calcular_adocao
        from core.robo.gravacao import gravar_lancamentos
        gravar_lancamentos("573623", "EPI", date(2025, 1, 1), date(2026, 10, 6), [self.linha("02/09/2026")],
                           datetime(2026, 10, 6, tzinfo=tz.utc))
        e = calcular_adocao(["573623"], date(2026, 1, 1), date(2026, 10, 6))["573623"]["modulos"]
        self.assertEqual((e["estoque_epi"]["situacao"], e["estoque_epi"]["qtd"]), ("ATIVO", 1))
        self.assertEqual(e["estoque_medicamentos"]["situacao"], "SEM MOVIMENTO")


class TravaDeTelasTests(TestCase):

    def test_robo_recusa_tela_fora_da_lista_sem_tocar_no_navegador(self):
        from unittest import mock
        from core.robo.navegador import TelaNaoPermitida, abrir_tela
        pagina = mock.Mock()
        with self.assertRaises(TelaNaoPermitida):
            abrir_tela(pagina, 189)
        pagina.get_by_role.assert_not_called()
        pagina.locator.assert_not_called()

    def test_todas_as_telas_usadas_no_codigo_estao_liberadas(self):
        import re
        from pathlib import Path
        from core.robo.navegador import TELAS_PERMITIDAS
        codigo = (Path(__file__).parent / "robo" / "telas.py").read_text(encoding="utf-8")
        usadas = {int(n) for n in re.findall(r"abrir_tela\(pagina, (\d+)\)", codigo)}
        self.assertEqual(usadas, set(TELAS_PERMITIDAS))


class EpiTests(TestCase):

    def setUp(self):
        from django.contrib.auth.models import User
        from core.models import Empresa, PerfilAcesso, Unidade
        from core.registros import funcionarios_por_nome
        funcionarios_por_nome.cache_clear()
        self.agora = datetime(2026, 9, 1, tzinfo=tz.utc)
        Empresa.objects.create(codigo="1", nome="Cliente A")
        self.u10 = Unidade.objects.create(empresa_codigo="1", codigo="10", nome="Colégio Centro", nome_busca="COLEGIO CENTRO")
        Unidade.objects.create(empresa_codigo="1", codigo="11", nome="Colégio Norte", nome_busca="COLEGIO NORTE")
        modulo = Modulo.objects.create(nome="Funcionários", codigo="193228", chave="x")
        for codigo, nome, unidade, situacao in (("7", "Maria Souza", "10", "Ativo"), ("8", "João Lima", "11", "Ativo"),
                                                ("9", "Ana Demitida", "10", "Inativo")):
            Foto.objects.create(modulo=modulo, empresa_codigo="1", chave=codigo, hash="h", visto_desde=self.agora, visto_ate=self.agora,
                                dados={"CODIGO": codigo, "NOME": nome, "CODIGOUNIDADE": unidade, "SITUACAO": situacao})
        diretor = User.objects.create_user("diretor", password="x")
        PerfilAcesso.objects.create(usuario=diretor, telas=TELAS_ANTIGAS).unidades.add(self.u10)

    def entrega(self, codigo, nome, data, troca, epi="LUVA", biometria=None, qtd="2"):
        return {"CODIGOEMPRESA": "1", "NOME": "Cliente A", "CODIGOENTREGAEPI": codigo, "DATAENTREGA": data, "DATATROCA": troca,
                "CODIGOEPI": epi, "NOMEEPI": epi.title(), "QTDEPIENTREGUE": qtd, "NOMEFUNCIONARIO": nome, "NOMESETOR": "Limpeza",
                "DATAASSINATURABIOMETRICA": biometria or "", "HORAASSINATURABIOMETRICA": "17:51" if biometria else ""}

    def gravar_entregas(self, linhas):
        gravar(FONTES["entregas_epi"], linhas, "1", date(2026, 1, 1), date(2026, 12, 31), self.agora)

    def test_entrega_liga_o_funcionario_pelo_nome_e_guarda_a_biometria(self):
        from core.models import EntregaEpi
        self.gravar_entregas([self.entrega("e1", "maria  souza", "02/03/2026", "02/09/2026", biometria="02/03/2026")])
        e = EntregaEpi.objects.get()
        self.assertEqual((e.funcionario_codigo, e.unidade_codigo, e.data_troca), ("7", "10", date(2026, 9, 2)))
        self.assertEqual(timezone.localtime(e.assinatura_biometrica, ZoneInfo("America/Sao_Paulo")).strftime("%d/%m/%Y %H:%M"), "02/03/2026 17:51")

    def test_vencidos_em_uso_e_auditoria(self):
        from unittest import mock
        from core.epi import painel_epi
        self.gravar_entregas([
            # Maria: luva vencida em 01/06 e trocada só em 10/07 -> vencida em junho; a nova está em dia
            self.entrega("e1", "Maria Souza", "01/03/2026", "01/06/2026", biometria="01/03/2026"),
            self.entrega("e2", "Maria Souza", "10/07/2026", "10/12/2026"),
            # João: assinou na biometria
            self.entrega("e3", "João Lima", "05/08/2026", "05/09/2026", epi="BOTA", qtd="1", biometria="05/08/2026"),
            # Demitida: não conta como em uso; sem assinatura nem ficha -> pendente
            self.entrega("e4", "Ana Demitida", "06/08/2026", "06/12/2026"),
        ])
        with mock.patch("core.epi.hoje", return_value=date(2026, 10, 1)):
            p = painel_epi(["1"], date(2026, 1, 1), date(2026, 10, 1))
        meses = {m["mes"]: m for m in p["por_mes"]}
        self.assertEqual((meses["2026-03"]["entregues"], meses["2026-06"]["vencidos"], meses["2026-09"]["vencidos"]), (2, 2, 1))
        self.assertEqual(p["em_uso"]["estados"], {"EM DIA": 1, "A VENCER": 0, "VENCIDO": 1, "SEM DATA": 0})
        a = p["auditoria"]
        self.assertEqual((a["entregues"], a["assinadas"], a["pendentes"], a["assinadas_pct"]), (4, 2, 2, 50))
        self.assertEqual(sorted((x["funcionario"], x["cargo"]) for x in a["pendencias"]), [("Ana Demitida", ""), ("Maria Souza", "")])

    def test_diretor_ve_so_a_propria_unidade(self):
        self.gravar_entregas([self.entrega("e1", "Maria Souza", "02/03/2026", "02/09/2026"),
                              self.entrega("e3", "João Lima", "05/08/2026", "05/09/2026")])
        entrar_como(self.client, "diretor")
        dados = self.client.get("/api/epi/?empresa=1&inicio=2026-01-01&fim=2026-10-01").json()
        self.assertEqual(dados["indicadores"]["entregas"], 1)
        self.assertEqual(self.client.get("/api/epi/?empresa=1&unidade=11").status_code, 404)

    def test_sem_empresa_mostra_todas_agrupando_por_empresa(self):
        from django.contrib.auth.models import User
        from core.models import Empresa, EntregaEpi, PerfilAcesso
        Empresa.objects.create(codigo="2", nome="Cliente B")
        self.gravar_entregas([self.entrega("e1", "Maria Souza", "02/03/2026", "02/09/2026", biometria="02/03/2026")])
        EntregaEpi.objects.create(empresa_codigo="2", codigo_entrega="b1", data_entrega=date(2026, 4, 1), quantidade=3,
                                  primeira_vez_visto=self.agora, atualizado_em=self.agora)
        equipe = User.objects.create_user("equipe", password="x")
        PerfilAcesso.objects.create(usuario=equipe, todas_empresas=True, telas=TELAS_ANTIGAS)
        entrar_como(self.client, "equipe")
        todas = self.client.get("/api/epi/?inicio=2026-01-01&fim=2026-10-01").json()
        self.assertEqual((todas["agrupamento"], todas["indicadores"]["entregas"], todas["indicadores"]["entregues"]), ("empresa", 2, 5))
        self.assertEqual(sorted(u["unidade"] for u in todas["auditoria"]["por_unidade"]), ["Cliente A", "Cliente B"])
        uma = self.client.get("/api/epi/?empresa=1&inicio=2026-01-01&fim=2026-10-01").json()
        self.assertEqual((uma["agrupamento"], uma["indicadores"]["entregas"], uma["filtro"]["empresa"]["nome"]), ("unidade", 1, "Cliente A"))


class AtestadosTelaTests(TestCase):

    def setUp(self):
        from django.contrib.auth.models import User
        from core.models import Empresa, PerfilAcesso, Unidade
        self.agora = datetime(2026, 11, 1, tzinfo=tz.utc)
        Empresa.objects.create(codigo="1", nome="Cliente A")
        self.u10 = Unidade.objects.create(empresa_codigo="1", codigo="10", nome="Colégio Centro", nome_busca="COLEGIO CENTRO")
        Unidade.objects.create(empresa_codigo="1", codigo="11", nome="Colégio Norte", nome_busca="COLEGIO NORTE")
        diretor = User.objects.create_user("diretor", password="x")
        PerfilAcesso.objects.create(usuario=diretor, telas=TELAS_ANTIGAS).unidades.add(self.u10)
        sem_tela = User.objects.create_user("sem_tela", password="x")
        PerfilAcesso.objects.create(usuario=sem_tela, todas_empresas=True, telas=["exames"])

    def atestado(self, codigo, funcionario, unidade="Colégio Centro", inicio=date(2026, 10, 5), dias=3, horas="00:00", ficha=None, **extra):
        from core.models import Atestado
        return Atestado.objects.create(empresa_codigo="1", codigo_atestado=codigo, funcionario_codigo=funcionario, unidade_nome=unidade,
                                       setor_nome="Limpeza", data_inicio=inicio, data_ficha=ficha or inicio, dias_afastados=dias,
                                       horas_afastado=horas, primeira_vez_visto=self.agora, atualizado_em=self.agora, **extra)

    def recebido(self, hash_, envio, status, analisado, unidade="Colégio Centro", movimentacao=None):
        from core.models import AtestadoRecebido
        return AtestadoRecebido.objects.create(empresa_codigo="1", funcionario_hash=hash_, data_envio=envio, unidade_nome=unidade,
                                               status=status, analisado=analisado, data_ultima_movimentacao=movimentacao,
                                               primeira_vez_visto=self.agora, atualizado_em=self.agora)

    def painel(self, **filtros):
        from core.atestados import painel_atestados
        return painel_atestados(["1"], date(2026, 9, 1), date(2026, 11, 30), **filtros)

    def test_recebidos_contam_analisados_pendentes_e_tempo(self):
        self.recebido("a", date(2026, 10, 1), "Aprovados", True, movimentacao=date(2026, 10, 3))
        self.recebido("b", date(2026, 10, 2), "Reprovados", True, movimentacao=date(2026, 10, 7))
        self.recebido("c", date(2026, 11, 2), "Pendentes", False, unidade="Colégio Norte")
        self.recebido("d", date(2025, 1, 2), "Aprovados", True)  # fora do período
        r = self.painel()["recebidos"]
        self.assertEqual((r["total"], r["analisados"], r["pendentes"], r["taxa_analise"]), (3, 2, 1, 66.7))
        self.assertEqual(r["tempo_mediano_dias"], 3.5)  # 2 e 5 dias
        meses = {m["mes"]: m for m in r["por_mes"]}
        self.assertEqual((meses["2026-10"]["analisados"], meses["2026-11"]["pendentes"], meses["2026-09"]["analisados"]), (2, 1, 0))
        self.assertEqual({u["unidade"]: u["pendentes"] for u in r["por_unidade"]}, {"Colégio Centro": 0, "Colégio Norte": 1})

    def test_absenteismo_periodo_pelo_inicio_e_sem_removidos(self):
        a = self.atestado("1", "7", inicio=date(2026, 10, 5), dias=4)
        self.atestado("2", "8", inicio=None, ficha=date(2026, 9, 10), dias=2)  # sem início: vale a data da ficha
        self.atestado("3", "9", inicio=date(2026, 8, 30), ficha=date(2026, 9, 2), dias=9)  # começou antes do período
        removido = self.atestado("4", "10", dias=5)
        removido.removido_no_soc = self.agora
        removido.save()
        ab = self.painel()["absenteismo"]
        self.assertEqual((ab["total"], ab["dias"], ab["pessoas"]), (2, 6, 2))
        self.assertEqual(ab["media_dias"], 3.0)
        self.assertEqual(a.dias_afastados, 4)

    def test_zero_dia_conta_atestado_mas_nao_entra_na_media(self):
        self.atestado("1", "7", dias=4)
        self.atestado("2", "8", dias=0)  # sem dias nem horas
        self.atestado("3", "9", dias=0, horas="01:30")  # por horas
        ab = self.painel()["absenteismo"]
        self.assertEqual((ab["total"], ab["dias"], ab["media_dias"]), (3, 4, 4.0))
        faixas = {f["faixa"]: f["total"] for f in ab["faixas"]}
        self.assertEqual((faixas["Sem dias nem horas"], faixas["Por horas"], faixas["3 a 5 dias"]), (1, 1, 1))
        avisos = {l["funcionario_codigo"]: [v["tipo"] for v in l["avisos"]] for l in ab["lista"]}
        self.assertEqual(avisos["9"], ["horas"])

    def test_reincidente_so_com_dois_atestados_e_longo_com_quinze_dias(self):
        self.atestado("1", "7", inicio=date(2026, 10, 1), dias=2)
        self.atestado("2", "7", inicio=date(2026, 10, 20), dias=15)
        self.atestado("3", "8", inicio=date(2026, 10, 3), dias=1)
        ab = self.painel()["absenteismo"]
        self.assertEqual((ab["pessoas"], ab["reincidentes"]), (2, 1))
        avisos = {(l["funcionario_codigo"], l["dias"]): [v["tipo"] for v in l["avisos"]] for l in ab["lista"]}
        self.assertEqual(avisos[("7", 2)], ["reincidente"])
        self.assertEqual(avisos[("7", 15)], ["reincidente", "longo"])
        self.assertEqual(avisos[("8", 1)], [])

    def test_lista_nao_expoe_nome_cpf_nem_cid(self):
        self.atestado("1", "7")
        linha = self.painel()["absenteismo"]["lista"][0]
        for proibido in ("nome", "cpf", "cid", "funcionario"):
            self.assertFalse([k for k in linha if proibido in k and k != "funcionario_codigo"], proibido)

    def test_diretor_ve_so_a_propria_unidade_e_a_tela_pode_ser_bloqueada(self):
        self.atestado("1", "7", unidade="Colégio Centro")
        self.atestado("2", "8", unidade="Colégio Norte")
        self.atestado("3", "9", unidade="Unidade desconhecida")  # sem ligação com o cadastro: restrito não vê
        entrar_como(self.client, "diretor")
        dados = self.client.get("/api/atestados/?empresa=1&inicio=2026-09-01&fim=2026-11-30").json()
        self.assertEqual(dados["absenteismo"]["total"], 1)
        self.assertEqual(self.client.get("/api/atestados/?empresa=1&unidade=11").status_code, 404)
        entrar_como(self.client, "sem_tela")
        self.assertEqual(self.client.get("/api/atestados/").status_code, 403)


class TreinamentosQuestionariosTests(TestCase):

    def setUp(self):
        from django.contrib.auth.models import User
        from core.models import Empresa, PerfilAcesso, PresencaTreinamento, Questionario, Unidade
        agora = datetime(2026, 9, 1, tzinfo=tz.utc)
        Empresa.objects.create(codigo="1", nome="Cliente A")
        u10 = Unidade.objects.create(empresa_codigo="1", codigo="10", nome="Colégio Centro", nome_busca="COLEGIO CENTRO")
        Unidade.objects.create(empresa_codigo="1", codigo="11", nome="Colégio Norte", nome_busca="COLEGIO NORTE")
        funcionarios = Modulo.objects.create(nome="Funcionários", codigo="193228", chave="x")
        turmas = Modulo.objects.create(nome="Turmas", codigo="219639", chave="x")
        for codigo, nome, situacao in (("7", "Maria Souza", "Ativo"), ("8", "João Lima", "Ativo"), ("9", "Ana Saiu", "Inativo")):
            Foto.objects.create(modulo=funcionarios, empresa_codigo="1", chave=codigo, hash="h", visto_desde=agora, visto_ate=agora,
                                dados={"CODIGO": codigo, "NOME": nome, "SITUACAO": situacao})
        for chave, turma, curso, periodicidade in (("1", "Brigada 2025", "Brigada de incêndio", "12"), ("2", "NR 6 turma A", "NR 6 - EPI", "0")):
            Foto.objects.create(modulo=turmas, empresa_codigo="1", chave=chave, hash="h", visto_desde=agora, visto_ate=agora,
                                dados={"NOMETURMA": turma, "NOMECURSO": curso, "PERIODICIDADECURSO": periodicidade, "ADMISSIONAL": "Não"})

        def presenca(func, turma, dia, unidade, presencas=1, chamadas=1):
            PresencaTreinamento.objects.create(empresa_codigo="1", funcionario_codigo=func, nome_turma=turma, data_lista=dia,
                                               unidade_nome=unidade, chamadas=chamadas, presencas=presencas,
                                               primeira_vez_visto=agora, atualizado_em=agora)
        presenca("7", "Brigada 2025", date(2025, 8, 10), "Colégio Centro")
        presenca("9", "Brigada 2025", date(2025, 8, 10), "Colégio Centro")
        presenca("8", "NR 6 turma A", date(2026, 3, 5), "Colégio Norte", presencas=0, chamadas=2)  # faltou
        Questionario.objects.create(empresa_codigo="1", codigo="5", nome="HSE 2026", modelo="HSE-IT", anonimo=True,
                                    data_inicio=date(2026, 8, 1), data_fim=date(2026, 12, 31), links_gerados=10,
                                    links_respondidos=4, links_pendentes=6, primeira_vez_visto=agora, atualizado_em=agora)
        diretor = User.objects.create_user("diretor", password="x")
        PerfilAcesso.objects.create(usuario=diretor, telas=TELAS_ANTIGAS).unidades.add(u10)
        equipe = User.objects.create_user("equipe", password="x")
        PerfilAcesso.objects.create(usuario=equipe, todas_empresas=True, telas=TELAS_ANTIGAS)

    def test_treinamentos_presenca(self):
        from core.treinamentos import painel_treinamentos
        p = painel_treinamentos(["1"], date(2025, 1, 1), date(2026, 10, 1))
        i = p["indicadores"]
        self.assertEqual((i["turmas"], i["participantes"], i["chamadas"], i["presencas"], i["faltosos"]), (2, 3, 4, 2, 1))
        self.assertEqual(p["cursos"][0], {"curso": "Brigada de incêndio", "participantes": 2})
        self.assertNotIn("reciclagem", p)
        # Fora do período não conta
        self.assertEqual(painel_treinamentos(["1"], date(2026, 1, 1), date(2026, 10, 1))["indicadores"]["turmas"], 1)

    def test_diretor_ve_treinamentos_e_questionarios_da_propria_unidade(self):
        from core.models import Questionario
        entrar_como(self.client, "diretor")
        t = self.client.get("/api/treinamentos/?inicio=2025-01-01&fim=2026-10-01").json()
        self.assertEqual(t["indicadores"]["participantes"], 2)  # só o Colégio Centro
        consulta = "/api/questionarios/?inicio=2026-01-01&fim=2026-10-01"
        self.assertEqual(self.client.get(consulta).json()["indicadores"]["questionarios"], 0)  # público ainda não lido
        Questionario.objects.filter(codigo="5").update(publico_alvo=[{"unidade": "COLÉGIO NORTE", "setor": "Todos", "cargo": "Todos"}])
        self.assertEqual(self.client.get(consulta).json()["indicadores"]["questionarios"], 0)  # de outra unidade
        Questionario.objects.filter(codigo="5").update(publico_alvo=[{"unidade": "Colégio Centro", "setor": "Todos", "cargo": "Todos"}])
        dados = self.client.get(consulta).json()
        self.assertEqual((dados["indicadores"]["questionarios"], dados["questionarios"][0]["publico"]), (1, "Colégio Centro"))
        self.assertEqual(self.client.get("/api/questionarios/?empresa=1&unidade=11").status_code, 404)

    def test_questionarios_da_empresa(self):
        entrar_como(self.client, "equipe")
        q = self.client.get("/api/questionarios/?empresa=1&inicio=2026-01-01&fim=2026-10-01").json()
        self.assertEqual((q["indicadores"]["questionarios"], q["indicadores"]["respostas_pct"]), (1, 40))
        self.assertEqual(q["questionarios"][0]["modelo"], "HSE-IT")


class QuestionarioRoboTests(TestCase):

    def test_questionario_que_ja_comecou_nao_vira_previsto_e_publico_nao_se_perde(self):
        from core.models import Questionario
        from core.robo.gravacao import gravar_totais_questionario
        agora = datetime(2026, 10, 6, tzinfo=tz.utc)
        q = Questionario.objects.create(empresa_codigo="1", codigo="4", nome="HSE-IT", data_inicio=date(2026, 8, 19),
                                        primeira_vez_visto=agora, atualizado_em=agora)
        gravar_totais_questionario(q, {"anonimo": True, "modelo": "HSE-IT", "todos_funcionarios": False,
                                       "publico_alvo": [{"unidade": "Escola Sobradinho", "setor": "Todos", "cargo": "Todos"}],
                                       "previsto": False, "links_gerados": 111, "links_respondidos": 35, "links_pendentes": 76}, agora)
        # Leitura seguinte: "Monitorar respostas" demorou e a tabela do público não foi lida
        gravar_totais_questionario(q, {"anonimo": True, "modelo": "", "todos_funcionarios": None, "publico_alvo": [],
                                       "previsto": True, "links_gerados": None, "links_respondidos": None, "links_pendentes": None},
                                   agora + timedelta(days=1))
        q.refresh_from_db()
        self.assertEqual((q.previsto, q.links_gerados, q.links_respondidos, q.modelo), (False, 111, 35, "HSE-IT"))
        self.assertEqual(q.publico_alvo[0]["unidade"], "Escola Sobradinho")

    def test_publico_com_unidade_todas_alcanca_todas_as_ativas(self):
        from core.models import Questionario
        from core.questionarios import unidades_do_questionario
        q = Questionario(publico_alvo=[{"unidade": "Todas", "setor": "Limpeza", "cargo": "Todos"}])
        self.assertEqual(unidades_do_questionario(q, {}, ["10", "11"]), {"10", "11"})
        q = Questionario(publico_alvo=[{"unidade": "Colégio Centro", "setor": "Todos", "cargo": "Todos"}])
        self.assertEqual(unidades_do_questionario(q, {"COLEGIO CENTRO": "10"}, ["10", "11"]), {"10"})


class RelatorioAdocaoTests(TestCase):

    def setUp(self):
        from django.contrib.auth.models import User
        from core.models import Empresa, PerfilAcesso, Unidade
        agora = datetime(2026, 9, 1, tzinfo=tz.utc)
        a = Empresa.objects.create(codigo="1", nome="Cliente A")
        Empresa.objects.create(codigo="2", nome="Cliente B")
        u10 = Unidade.objects.create(empresa_codigo="1", codigo="10", nome="Colégio Centro", nome_busca="COLEGIO CENTRO")
        Ficha.objects.create(empresa_codigo="1", sequencia_ficha="f1", data_ficha=date(2026, 8, 20), primeira_vez_visto=agora, atualizado_em=agora)
        cliente = User.objects.create_user("cliente", password="x")
        PerfilAcesso.objects.create(usuario=cliente, telas=TELAS_ANTIGAS).empresas.add(a)
        diretor = User.objects.create_user("diretor", password="x")
        PerfilAcesso.objects.create(usuario=diretor, telas=TELAS_ANTIGAS).unidades.add(u10)
        equipe = User.objects.create_user("equipe", password="x")
        PerfilAcesso.objects.create(usuario=equipe, todas_empresas=True, telas=TELAS_ANTIGAS)

    def test_relatorio_cruzado_de_duas_empresas(self):
        entrar_como(self.client, "equipe")
        r = self.client.get("/api/relatorio/?empresas=1,2&inicio=2026-01-01&fim=2026-09-01").json()
        self.assertEqual([e["nome"] for e in r["empresas"]], ["Cliente A", "Cliente B"])
        self.assertEqual(r["empresas"][0]["modulos"]["exames"]["situacao"], "ATIVO")
        exames = next(m for m in r["resumo"]["por_modulo"] if m["chave"] == "exames")
        self.assertEqual((exames["ATIVO"], exames["SEM MOVIMENTO"], exames["qtd"]), (1, 1, 1))
        pdf = self.client.get("/api/relatorio/pdf/?empresas=1,2&inicio=2026-01-01&fim=2026-09-01")
        self.assertEqual((pdf.status_code, pdf["Content-Type"]), (200, "application/pdf"))
        self.assertTrue(pdf.content.startswith(b"%PDF"))

    def test_cliente_so_gera_das_proprias_empresas_e_diretor_nao_gera(self):
        entrar_como(self.client, "cliente")
        self.assertEqual(self.client.get("/api/relatorio/?empresas=1").status_code, 200)
        self.assertEqual(self.client.get("/api/relatorio/?empresas=1,2").status_code, 404)
        self.assertEqual(self.client.get("/api/relatorio/").status_code, 400)
        entrar_como(self.client, "diretor")
        self.assertEqual(self.client.get("/api/relatorio/?empresas=1").status_code, 200)
        self.assertEqual(self.client.get("/api/relatorio/?empresas=1&unidades=99").status_code, 404)

    def test_html_tem_detalhamento_e_nao_cita_modulos_que_nao_se_aplicam(self):
        entrar_como(self.client, "equipe")
        html = self.client.get("/api/relatorio/html/?empresas=1&inicio=2026-01-01&fim=2026-09-01").content.decode()
        for trecho in ("Detalhamento por módulo", "Documentação entregue", "Uso por unidade", "Colégio Centro"):
            self.assertIn(trecho, html)
        for trecho in ("Vacinação", "Medicamentos", "Atividades Ambulatoriais", "Não se aplica", "(app)"):
            self.assertNotIn(trecho, html)

    def test_vidas_admitidos_e_inativados_no_periodo(self):
        from core.relatorio_detalhe import contar_vidas
        agora = datetime(2026, 9, 1, tzinfo=tz.utc)
        modulo = Modulo.objects.create(nome="Funcionários", codigo="193228", chave="x")
        for cod, dados in (
                ("1", {"SITUACAO": "Ativo", "DATA_ADMISSAO": "10/03/2026", "CODIGOUNIDADE": "10"}),
                ("2", {"SITUACAO": "Afastado", "DATA_ADMISSAO": "10/03/2020", "CODIGOUNIDADE": "10"}),
                # Inativo sem data de demissão: vale a última alteração do cadastro
                ("3", {"SITUACAO": "Inativo", "DATA_ADMISSAO": "10/03/2020", "DATA_DEMISSAO": "", "DATAULTALTERACAO": "05/05/2026", "CODIGOUNIDADE": "10"}),
                ("4", {"SITUACAO": "Inativo", "DATA_ADMISSAO": "10/03/2020", "DATA_DEMISSAO": "01/12/2025", "DATAULTALTERACAO": "05/05/2026", "CODIGOUNIDADE": "10"})):
            Foto.objects.create(modulo=modulo, empresa_codigo="1", chave=cod, hash="h", visto_desde=agora, visto_ate=agora,
                                dados={"CODIGO": cod, **dados})
        v = contar_vidas("1", date(2026, 1, 1), date(2026, 9, 1))
        self.assertEqual({k: v["total"][k] for k in ("vidas", "afastados", "admitidos", "inativados")},
                         {"vidas": 2, "afastados": 1, "admitidos": 1, "inativados": 1})
        self.assertEqual(v["por_unidade"]["10"]["vidas"], 2)

    def test_documentacao_pelo_criterio_do_monitor_antigo(self):
        from core.models import Documento
        from core.relatorio_detalhe import documentacao
        agora = datetime(2026, 9, 1, tzinfo=tz.utc)
        for arq, tipo, dia in (("p1", "14", date(2025, 6, 1)), ("p2", "4", date(2025, 9, 1)), ("l1", "5", date(2019, 1, 1))):
            Documento.objects.create(empresa_codigo="1", codigo_arquivo=arq, tipo_ged=tipo, unidade_codigo="10", data_upload=dia,
                                     primeira_vez_visto=agora, atualizado_em=agora)
        docs = {d["nome"].split(" ")[0]: d for d in documentacao("1", date(2026, 9, 1), ["10"])}
        self.assertEqual(docs["PGR"]["situacao"], "Documentação em atualização")  # 457 dias > 395
        self.assertEqual((docs["PCMSO"]["situacao"], docs["PCMSO"]["unidades"]), ("Documentação vigente", "1 de 1"))
        self.assertEqual(docs["LTCAT"]["situacao"], "Disponível")  # laudo não vence
        self.assertEqual(docs["Laudo"]["situacao"], "Não disponível")


class PlanilhaSuporteTests(TestCase):
    """Treinamentos de implantação e chamados lidos da planilha "Controles Suporte de Sistemas"."""

    def setUp(self):
        from django.contrib.auth.models import User
        from core.models import Empresa, PerfilAcesso, Unidade
        self.agora = datetime(2026, 10, 1, tzinfo=tz.utc)
        Empresa.objects.create(codigo="1", nome="AY1/EDUC - Associação Sul Paranaense - 1522")
        Unidade.objects.create(empresa_codigo="1", codigo="10", nome="Colégio Centro", nome_busca="COLEGIO CENTRO", cnpj="11.111.111/0026-86")
        PerfilAcesso.objects.create(usuario=User.objects.create_user("equipe", password="x"), todas_empresas=True, telas=TELAS_ANTIGAS)
        PerfilAcesso.objects.create(usuario=User.objects.create_user("cliente", password="x"), telas=TELAS_ANTIGAS).empresas.add(Empresa.objects.get(codigo="1"))

    def linha_2026(self, cnpj, status, blocos):
        """Linha da aba 2026: status por módulo (colunas 13-21) e blocos {chave: (prevista, realizada)}."""
        from core.planilha_suporte import MODULOS_IMPLANTACAO
        linha = [""] * 90
        linha[0], linha[8], linha[9], linha[11] = "ESC./COL.", "COLÉGIO CENTRO", cnpj, "Responsável"
        for m in MODULOS_IMPLANTACAO:
            linha[m["status"]] = status.get(m["chave"], "NÃO")
            prevista, realizada = blocos.get(m["chave"], ("", ""))
            linha[m["base"] + 1], linha[m["base"] + 3] = prevista, realizada
        return linha

    def test_regras_de_treinamento_realizado_atrasado_e_ano_anterior(self):
        from unittest import mock
        from core.implantacao import painel_implantacao
        from core.planilha_suporte import gravar
        cab = [["cabeçalho"], ["cabeçalho"]]
        antiga = [""] * 60
        antiga[7], antiga[11], antiga[50] = "COLÉGIO CENTRO", "11.111.111/0026-86", "10/05/2025"  # Treinamentos feito em 2025
        abas = {
            "Treinamentos unidades - 2026": cab + [self.linha_2026("11.111.111/0026-86", {"carga": "NÃO SE APLICA", "exames": "SIM"},
                                                                   {"exames": ("01/03/2026", "15/03/2026"), "epi": ("30/06/2026", ""),
                                                                    "meusoc": ("30/11/2026", "")})],
            "Treinamentos unidades - 2025": cab + [antiga],
        }
        gravar(abas, self.agora)
        with mock.patch("core.implantacao.hoje", return_value=date(2026, 10, 1)):
            p = painel_implantacao()
        u = p["unidades"][0]
        situacao = {m["chave"]: m["situacao"] for m in u["modulos"]}
        self.assertNotIn("carga", situacao)  # não se aplica: fora
        self.assertEqual((situacao["exames"], situacao["epi"], situacao["meusoc"], situacao["treinamentos"]),
                         ("REALIZADO", "ATRASADO", "PREVISTO", "REALIZADO"))
        self.assertEqual((u["nome"], u["empresas"]), ("Colégio Centro", ["AY1/EDUC - Associação Sul Paranaense - 1522"]))
        self.assertEqual((p["indicadores"]["previstos"], p["indicadores"]["realizados"]), (8, 2))

    def test_chamados_sem_nome_nem_descricao_e_correspondencia_da_equipe(self):
        from core.models import ChamadoSuporte
        from core.planilha_suporte import gravar
        cab = ["Nº chamado", "Status", "Nome do Suporte Inicial", "Data Inicial", "Hora Inicial", "Nome do usuário", "Instituição / Unidade",
               "Demanda", "O que foi", "Como foi resolvido", "Categoria", "Nome do Suporte Final", "Data Final", "Hora Final", "",
               "Tempo total do chamado (d:h:m:s)"]
        abas = {"Chamados Suporte - 2026": [cab,
                ["1", "Concluído", "Ana", "05/09/2026", "09:00", "Maria Usuária", "AY1 - Recursos Humanos", "SOC", "pediu algo", "resolvido",
                 "Criar cargo", "Ana", "05/09/2026", "09:30", "", "0:30:00"],
                ["2", "Concluído", "Ana", "06/09/2026", "09:00", "João", "CLÍNICA GRD", "SOC", "x", "y", "Acesso ao SOC", "Ana", "08/09/2026", "", "", "2:01:00:00"]]}
        gravar(abas, self.agora)
        c = ChamadoSuporte.objects.get(numero="1")
        self.assertEqual((c.minutos, c.instituicao), (30, "AY1 - Recursos Humanos"))
        self.assertNotIn("Maria", str(ChamadoSuporte.objects.values().first()))
        self.assertEqual(ChamadoSuporte.objects.get(numero="2").minutos, 2 * 1440 + 60)

        entrar_como(self.client, "cliente")
        self.assertEqual(self.client.get("/api/suporte/chamados/").status_code, 403)
        entrar_como(self.client, "equipe")
        # "AY1 - Recursos Humanos" liga sozinho pela sigla (AY1 = uma empresa só); a clínica fica para a equipe
        pendentes = self.client.get("/api/suporte/correspondencias/").json()["pendentes"]
        self.assertEqual({p["nome"] for p in pendentes}, {"CLÍNICA GRD"})
        self.client.post("/api/suporte/correspondencias/", {"nome": "CLÍNICA GRD", "nao_cliente": True}, content_type="application/json")
        self.assertEqual(self.client.get("/api/suporte/correspondencias/").json()["pendentes"], [])
        painel = self.client.get("/api/suporte/chamados/?inicio=2026-09-01&fim=2026-09-30").json()
        self.assertEqual((painel["indicadores"]["chamados"], painel["por_empresa"][0]["empresa_codigo"], painel["por_empresa"][0]["chamados"]), (2, "1", 1))
        self.assertEqual(self.client.get("/api/suporte/chamados/?empresa=1&inicio=2026-09-01&fim=2026-09-30").json()["indicadores"]["chamados"], 1)

    def test_cliente_ve_os_treinamentos_da_propria_empresa_no_relatorio(self):
        from core.planilha_suporte import gravar
        gravar({"Treinamentos unidades - 2026": [["c"], ["c"], self.linha_2026("11.111.111/0026-86", {}, {"exames": ("", "15/03/2026")})]}, self.agora)
        entrar_como(self.client, "cliente")
        self.assertEqual(self.client.get("/api/implantacao/").json()["indicadores"]["unidades"], 1)
        html = self.client.get("/api/relatorio/html/?empresas=1&inicio=2025-10-01&fim=2026-10-01").content.decode()
        self.assertIn("Treinamentos de implantação", html)
        self.assertNotIn("Chamados", html)


class LigacaoUnidadeEmpresaTests(TestCase):
    """Escolas "física" usam o CNPJ da mantenedora: a empresa sai da associação (Campo) e do perfil."""

    def test_escolhe_pela_associacao_e_pelo_perfil(self):
        from types import SimpleNamespace
        from core.implantacao import empresa_da_unidade
        nomes = {"1": "AX1/EDUC - ASSOCIAÇÃO CENTRAL PARANAENSE - 1922", "2": "AX3/EDUC - ASSOCIAÇÃO NORTE CATARINENSE - 1022",
                 "3": "AX1/SEDE - ASSOCIAÇÃO CENTRAL PARANAENSE - 1911", "4": "UX1/EDUC - UNIÃO SUL EXEMPLO - 1122"}
        ativas = set(nomes)

        def linha(campo, perfil, instituicao="COLÉGIO EXEMPLO X"):
            return SimpleNamespace(campo=campo, perfil=perfil, instituicao=instituicao)
        self.assertEqual(empresa_da_unidade(linha("AX3", "ESC./COL."), {"1", "2", "4"}, nomes, ativas, {}), ({"2"}, "associação (Campo)"))
        self.assertEqual(empresa_da_unidade(linha("AX1", "SEDE", "AX1 - SEDE"), {"1", "3"}, nomes, ativas, {}), ({"3"}, "perfil da instituição"))
        # sem associação: escola fica na Educação da associação, não na da união
        self.assertEqual(empresa_da_unidade(linha("", "ESC./COL."), {"1", "3", "4"}, nomes, ativas, {}), ({"1"}, "perfil da instituição"))
        self.assertEqual(empresa_da_unidade(linha("", ""), {"1", "2"}, nomes, ativas, {})[1], "ambígua")
        self.assertEqual(empresa_da_unidade(linha("", "", "COLÉGIO X"), {"1", "2"}, nomes, ativas, {"COLEGIO X": "2"}), ({"2"}, "correspondência da equipe"))


class TelasDoPerfilTests(TestCase):
    """Perfil de acesso com telas liberadas: menu (sessão) e API."""

    def setUp(self):
        from django.contrib.auth.models import User
        from core.models import Empresa, PerfilAcesso
        Empresa.objects.create(codigo="1", nome="Cliente A")
        self.enfermagem = PerfilAcesso.objects.create(usuario=User.objects.create_user("enfermagem", password="x"),
                                                      todas_empresas=True, telas=["exames", "convocacao"])
        PerfilAcesso.objects.create(usuario=User.objects.create_user("equipe", password="x"), todas_empresas=True, telas=TELAS_ANTIGAS)

    def test_so_as_telas_liberadas(self):
        entrar_como(self.client, "enfermagem")
        self.assertEqual(self.client.get("/api/sessao/").json()["telas"], ["exames", "convocacao"])
        self.assertEqual(self.client.get("/api/exames/").status_code, 200)
        self.assertEqual(self.client.get("/api/convocacao/").status_code, 200)
        for bloqueada in ("/api/adocao/", "/api/inicio/", "/api/vidas/", "/api/epi/", "/api/implantacao/", "/api/relatorio/?empresas=1"):
            self.assertEqual(self.client.get(bloqueada).status_code, 403, bloqueada)
        self.assertEqual(self.client.get("/api/empresas/").status_code, 200)  # lista dos filtros vale para todas as telas

    def test_sem_telas_marcadas_ve_todas(self):
        from core.acesso import CHAVES, SOB_LIBERACAO
        entrar_como(self.client, "equipe")
        # "todas" não inclui as demonstrações: essas só para quem for liberado
        self.assertEqual(self.client.get("/api/sessao/").json()["telas"], [c for c in CHAVES if c not in SOB_LIBERACAO])
        self.assertEqual(self.client.get("/api/adocao/").status_code, 200)


class TelaOcultaNaoApareceEmOutrasTests(TestCase):
    """Tela oculta no perfil: os dados dela também somem de dentro das outras telas (a pessoa nem percebe que ela existe)."""

    def test_sem_convocacao_nada_da_convocacao_aparece(self):
        from django.contrib.auth.models import User
        from core.models import Empresa, PerfilAcesso
        Empresa.objects.create(codigo="1", nome="Cliente A")
        PerfilAcesso.objects.create(usuario=User.objects.create_user("sem_conv", password="x"), todas_empresas=True,
                                    telas=["inicio", "exames", "vidas"])
        entrar_como(self.client, "sem_conv")
        inicio = self.client.get("/api/inicio/").json()
        self.assertEqual((inicio["vencidos"], inicio["alerta"]), (None, None))
        self.assertIsNone(self.client.get("/api/exames/").json()["indicadores"]["em_dia_pct"])
        self.assertFalse(self.client.get("/api/vidas/").json()["mostra_convocacao"])


class AuditoriaUsuariosSocTests(TestCase):

    def usuario(self, codigo, acesso, ativo="1", nome="Fulano"):
        return {"CD_USUARIO": codigo, "NOME": nome, "USUARIO_ATIVO": ativo, "DATA_ULTIMO_ACESSO": acesso,
                "TODAS_EMPRESAS": "0", "LOGIN_USUARIO": f"login{codigo}"}

    def test_classifica_e_ordena_pelos_mais_parados(self):
        from core.usuarios_soc import EM_USO, INATIVAR, NUNCA_ACESSOU, montar_linhas
        registros = [
            self.usuario("1", "01/10/2026 08:15:00"),
            self.usuario("2", "01/01/2026"),
            self.usuario("3", ""),
            self.usuario("4", "01/01/2020", ativo="0"),
            {"CD_USUARIO": "", "NOME": "Pessoa sem login"},
        ]
        linhas = montar_linhas(registros, date(2026, 10, 8), 90)
        self.assertEqual([(l["codigo"], l["situacao"]) for l in linhas],
                         [("3", NUNCA_ACESSOU), ("2", INATIVAR), ("1", EM_USO)])
        self.assertEqual(linhas[1]["dias"], 280)

    def test_inclui_inativos_quando_pedido(self):
        from core.usuarios_soc import montar_linhas
        linhas = montar_linhas([self.usuario("4", "01/01/2020", ativo="0")], date(2026, 10, 8), 90, so_ativos=False)
        self.assertEqual(linhas[0]["usuario_ativo"], "Não")

    def test_login_automatico_e_empresas_inativas(self):
        from core.usuarios_soc import aplicar_empresas, montar_linhas
        registros = [self.usuario("1", "01/10/2026"), {**self.usuario("2", ""), "LOGIN_USUARIO": "usuarioexemplo1684779913288"}]
        linhas = {l["codigo"]: l for l in montar_linhas(registros, date(2026, 10, 8), 90)}
        self.assertEqual((linhas["1"]["login_automatico"], linhas["2"]["login_automatico"]), ("Não", "Sim"))
        aplicar_empresas(linhas["1"], [{"CODIGOEMPRESA": "630279", "NOMEEMPRESA": "AX9", "EMPRESAATIVA": "sim"},
                                       {"CODIGOEMPRESA": "630441", "NOMEEMPRESA": "IX2", "EMPRESAATIVA": "não"}])
        aplicar_empresas(linhas["2"], [{"CODIGOEMPRESA": "630441", "NOMEEMPRESA": "IX2", "EMPRESAATIVA": "não"}])
        self.assertEqual((linhas["1"]["qtd_empresas"], linhas["1"]["so_empresas_inativas"]), (2, "Não"))
        self.assertEqual(linhas["2"]["so_empresas_inativas"], "Sim")
        self.assertEqual(linhas["1"]["empresas_texto"], "630279 - AX9; 630441 - IX2")

    def test_grava_le_do_banco_e_api_so_para_a_equipe(self):
        from django.contrib.auth.models import User
        from core.models import PerfilAcesso, UsuarioSoc
        from core.usuarios_soc import aplicar_empresas, gravar, linhas_do_banco, montar_linhas
        agora = datetime(2026, 10, 8, 12, tzinfo=tz.utc)
        linhas = montar_linhas([self.usuario("1", "01/01/2026"), self.usuario("2", "")], date(2026, 10, 8), 90)
        aplicar_empresas(linhas[1], [{"CODIGOEMPRESA": "630279", "NOMEEMPRESA": "AX9", "EMPRESAATIVA": "sim"}])
        gravar(linhas, agora)
        # Segunda leitura: o usuário 2 saiu (inativado) e o 1 deu erro nas empresas -> mantém as anteriores
        gravar([{**l, "empresas": [], "empresas_lidas": False} for l in linhas if l["codigo"] == "1"], agora)
        self.assertEqual(list(UsuarioSoc.objects.values_list("codigo", flat=True)), ["1"])
        lidas = linhas_do_banco(date(2026, 10, 8), 300)
        self.assertEqual((lidas[0]["situacao"], lidas[0]["empresas_texto"]), ("Em uso", "630279 - AX9"))

        cliente = User.objects.create_user("cliente", password="x")
        PerfilAcesso.objects.create(usuario=cliente, telas=TELAS_ANTIGAS)
        self.client.force_login(cliente)
        self.assertEqual(self.client.get("/api/usuarios-soc/").status_code, 403)
        equipe = User.objects.create_user("equipe", password="x")
        PerfilAcesso.objects.create(usuario=equipe, todas_empresas=True, telas=TELAS_ANTIGAS)
        self.client.force_login(equipe)
        resposta = self.client.get("/api/usuarios-soc/?dias=30").json()
        self.assertEqual((resposta["dias"], resposta["indicadores"]["inativar"]), (30, 1))
        self.assertEqual(self.client.get("/api/usuarios-soc/exportar/")["Content-Type"],
                         "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


class SincronizacaoInCompanyTests(TestCase):
    def test_duas_leituras_e_aviso(self):
        from datetime import date, timedelta
        from unittest import mock
        from core import incompany, sincronizacao_incompany as sinc
        from core.models import AtendimentoInCompany
        dia = timezone.localdate()
        a = AtendimentoInCompany.objects.create(empresa_codigo="1", unidade_codigo="10", unidade_nome="UX4/SED", data=dia,
                                                prestador_nome="Clinica")
        futuro = AtendimentoInCompany.objects.create(empresa_codigo="1", unidade_codigo="10", unidade_nome="X",
                                                     data=timezone.localdate() + timedelta(days=3), prestador_nome="Clinica")
        self.assertEqual(sinc.devidos(timezone.localdate()), [a])  # 1ª leitura é no próprio dia
        with mock.patch.object(sinc, "_ler", return_value=0) as ler:
            r = sinc.sincronizar([a, futuro])
        self.assertEqual(ler.call_count, 2)  # exames do dia + parecer da empresa
        self.assertEqual(len(r["ok"]), 1)
        self.assertEqual(len(r["erros"]), 1)  # atendimento futuro
        a.refresh_from_db()
        self.assertEqual(a.sincronizacoes, 1)
        self.assertEqual(sinc.devidos(timezone.localdate()), [])  # 2ª só no dia seguinte
        self.assertFalse(incompany.dados_do_atendimento(a)["dados_atualizados"])
        a.sincronizacoes = 2
        self.assertTrue(incompany.dados_do_atendimento(a)["dados_atualizados"])


class CertificadoIndividualTests(TestCase):
    """Certificado individual gerado sobre um layout (PDF) fictício incluído no projeto."""

    def _pagina(self, **extra):
        import pymupdf
        from certificacao.gerador import LAYOUTS_DIR, gerar_certificado
        pdf = gerar_certificado(LAYOUTS_DIR / "nr35-a1b2c3.pdf", "padrao", "Camila Prado da Cruz Alves",
                                "NR 35 - Trabalho em Altura", date(2026, 5, 4), date(2027, 5, 4), **extra)
        return pymupdf.open("pdf", pdf)[0]

    def test_nome_curso_e_datas_aparecem_no_certificado(self):
        texto = " ".join(self._pagina().get_text().split())
        self.assertIn("Camila Prado da Cruz Alves", texto)
        self.assertIn("NR 35 - Trabalho em Altura", texto)
        self.assertIn("4 de maio de 2026", texto)
        self.assertIn("4 de maio de 2027", texto)

    def test_data_fica_na_linha_do_rotulo(self):
        pag = self._pagina()
        rotulo = pag.search_for("Data de finalização:")[0]
        data = pag.search_for("4 de maio de 2026")[0]
        self.assertAlmostEqual(data.y1, rotulo.y1, delta=3)
