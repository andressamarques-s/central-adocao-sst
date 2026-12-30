from datetime import timedelta
from io import BytesIO

import openpyxl
from django.contrib.auth.models import User
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from core.models import Empresa, PerfilAcesso, Questionario, Unidade


class SemDadoPorUnidadeTests(TestCase):
    """Quem só vê algumas unidades não recebe o total de um questionário que alcança outras."""

    def setUp(self):
        Empresa.objects.create(codigo="1", nome="ESCOLA MODELO", ativo=True)
        for codigo, nome in (("10", "SEDE"), ("20", "FILIAL")):
            Unidade.objects.create(empresa_codigo="1", codigo=codigo, nome=nome, nome_busca=nome, ativa=True)
        hoje = timezone.localdate()
        publicos = {"so-sede": ["Sede"], "duas": ["Sede", "Filial"], "desconhecida": ["Sede", "Anexo Novo"], "todos": None}
        for codigo, unidades in publicos.items():
            Questionario.objects.create(
                empresa_codigo="1", codigo=codigo, nome=codigo, data_inicio=hoje - timedelta(days=5), data_fim=hoje,
                todos_funcionarios=unidades is None, publico_alvo=[{"unidade": u} for u in unidades or []],
                links_gerados=10, links_respondidos=4, links_pendentes=6,
                primeira_vez_visto=timezone.now(), atualizado_em=timezone.now())

    def cliente(self, nome, todas=False):
        usuario = User.objects.create_user(nome, password="x")
        perfil = PerfilAcesso.objects.create(usuario=usuario, todas_empresas=todas, telas=["questionarios"],
                                             permissoes={"questionarios": ["consulta", "exportar"]})
        if not todas:
            perfil.unidades.add(Unidade.objects.get(codigo="10"))
        cliente = APIClient()
        cliente.force_authenticate(usuario)
        return cliente

    def test_so_o_questionario_da_propria_unidade_mostra_numeros(self):
        dados = self.cliente("ana").get("/api/questionarios/").json()
        linhas = {q["codigo"]: q for q in dados["questionarios"]}
        self.assertEqual(linhas["so-sede"]["gerados"], 10)
        for codigo in ("duas", "desconhecida", "todos"):
            self.assertIsNone(linhas[codigo]["gerados"], codigo)
            self.assertIsNone(linhas[codigo]["respostas_pct"], codigo)
        self.assertEqual(linhas["duas"]["publico"], "Sede, outras unidades")
        self.assertEqual(linhas["desconhecida"]["publico"], "Sede, outras unidades")
        self.assertEqual((dados["indicadores"]["gerados"], dados["indicadores"]["sem_dado_por_unidade"]), (10, 3))
        self.assertEqual(dados["por_empresa"][0]["gerados"], 10)

    def test_equipe_filtrando_uma_unidade_continua_vendo_tudo(self):
        dados = self.cliente("bia", todas=True).get("/api/questionarios/?empresa=1&unidade=10").json()
        self.assertEqual({q["gerados"] for q in dados["questionarios"]}, {10})
        self.assertFalse(dados["so_algumas_unidades"])

    def test_excel_nao_leva_os_totais_escondidos(self):
        resposta = self.cliente("caio").get("/api/questionarios/exportar/")
        livro = openpyxl.load_workbook(BytesIO(resposta.content))
        linhas = {r[1]: r for r in livro["Questionários"].iter_rows(min_row=2, values_only=True)}
        self.assertEqual(linhas["duas"][9:13], ("Sem dado por unidade",) * 4)
        self.assertNotIn("Filial", linhas["duas"][4])
        self.assertEqual(linhas["so-sede"][9], 10)
        total = list(livro["Resumo por empresa"].iter_rows(values_only=True))[-1]
        self.assertEqual(total[2:4], (10, 4))
