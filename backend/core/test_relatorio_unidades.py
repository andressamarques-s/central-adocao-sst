"""Relatório de adoção por unidade: o que aparece, o que fica de fora e quem pode pedir."""
from datetime import date, datetime, timezone as tz

from django.contrib.auth.models import User
from django.test import TestCase

from core.models import (Documento, Empresa, Ficha, Foto, Modulo, PerfilAcesso, Questionario, TreinamentoImplantacao,
                         Unidade)
from core.relatorio import montar_relatorio, renderizar_relatorio
from core.tests import TELAS_ANTIGAS, entrar_como


class UnidadesNoRelatorioTests(TestCase):
    def setUp(self):
        Empresa.objects.create(codigo="1", nome="Cliente A")
        Unidade.objects.create(empresa_codigo="1", codigo="10", nome="Centro", nome_busca="CENTRO")
        Unidade.objects.create(empresa_codigo="1", codigo="11", nome="Norte", nome_busca="NORTE")

    def nomes(self, **extra):
        e = montar_relatorio(["1"], date(2026, 1, 1), date(2026, 9, 1), **extra)["empresas"][0]
        return sorted(u["nome"] for u in e["cards"] + e["sem_uso"])

    def test_sem_escolha_traz_todas(self):
        self.assertEqual(self.nomes(), ["Centro", "Norte"])

    def test_so_as_escolhidas(self):
        self.assertEqual(self.nomes(escolhidas=["10"]), ["Centro"])


class VidasPorUnidadeTests(TestCase):
    def setUp(self):
        agora = datetime(2026, 9, 1, tzinfo=tz.utc)
        Empresa.objects.create(codigo="1", nome="Cliente A")
        Unidade.objects.create(empresa_codigo="1", codigo="10", nome="Centro", nome_busca="CENTRO")
        Unidade.objects.create(empresa_codigo="1", codigo="11", nome="Norte", nome_busca="NORTE")
        modulo = Modulo.objects.create(nome="Funcionários", codigo="193228", chave="x")
        for func, unidade in (("7", "10"), ("8", "11"), ("9", "11")):
            Foto.objects.create(modulo=modulo, empresa_codigo="1", chave=func, hash="h", visto_desde=agora, visto_ate=agora,
                                dados={"CODIGO": func, "CODIGOUNIDADE": unidade, "SITUACAO": "Ativo"})

    def ativos(self, **extra):
        return montar_relatorio(["1"], date(2026, 1, 1), date(2026, 9, 1), **extra)["empresas"][0]["vidas"]["ativos"]

    def test_vidas(self):
        self.assertEqual(self.ativos(), 3)
        self.assertEqual(self.ativos(escolhidas=["10"]), 1)
        self.assertEqual(self.ativos(escolhidas=["10", "11"]), 3)
        self.assertEqual(self.ativos(escolhidas=[]), 0)


class DetalhePorUnidadeTests(TestCase):
    def setUp(self):
        agora = datetime(2026, 9, 1, tzinfo=tz.utc)
        Empresa.objects.create(codigo="1", nome="Cliente A")
        Unidade.objects.create(empresa_codigo="1", codigo="10", nome="Unidade Centro", nome_busca="UNIDADE CENTRO")
        Unidade.objects.create(empresa_codigo="1", codigo="11", nome="Unidade Norte", nome_busca="UNIDADE NORTE")
        modulo = Modulo.objects.create(nome="Funcionários", codigo="193228", chave="x")
        for func, unidade in (("7", "10"), ("8", "11"), ("9", "11")):
            Foto.objects.create(modulo=modulo, empresa_codigo="1", chave=func, hash="h", visto_desde=agora, visto_ate=agora,
                                dados={"CODIGO": func, "CODIGOUNIDADE": unidade, "SITUACAO": "Ativo"})
        for seq, func in (("a", "7"), ("b", "8"), ("c", "9"), ("d", "sem-cadastro")):
            Ficha.objects.create(empresa_codigo="1", sequencia_ficha=seq, funcionario_codigo=func, tipo_ficha="2",
                                 data_ficha=date(2026, 8, 1), primeira_vez_visto=agora, atualizado_em=agora)

    def secao(self, **extra):
        return montar_relatorio(["1"], date(2026, 1, 1), date(2026, 9, 1), **extra)

    def exames(self, dados):
        return next(b for b in dados["empresas"][0]["detalhe"] if b["chave"] == "exames")

    def test_empresa_inteira_nao_muda(self):
        b = self.exames(self.secao())
        self.assertEqual([l["nome"] for l in b["linhas"]], ["Unidade Centro", "Unidade Norte", "Sem unidade identificada"])
        self.assertTrue(b["resumo"] and b["total"])

    def test_so_a_escolhida_sem_numero_da_empresa(self):
        dados = self.secao(escolhidas=["10"])
        b = self.exames(dados)
        self.assertEqual([l["nome"] for l in b["linhas"]], ["Unidade Centro"])
        self.assertFalse(b["resumo"] or b["distribuicao"] or b["total"])
        self.assertEqual(dados["empresas"][0]["tipos_exame"], [])
        for bloco in dados["empresas"][0]["detalhe"]:
            self.assertFalse([l for l in bloco["linhas"] if l["nome"] in ("Unidade Norte", "Sem unidade identificada")])
        renderizar_relatorio(dados)

    def test_questionario_nao_vaza_numero_da_empresa(self):
        agora = datetime(2026, 9, 1, tzinfo=tz.utc)
        Questionario.objects.create(empresa_codigo="1", codigo="5", nome="Q", data_inicio=date(2026, 8, 1), previsto=False,
                                    links_gerados=30, links_respondidos=20, primeira_vez_visto=agora, atualizado_em=agora)
        dados = self.secao(escolhidas=["10"])
        for bloco in dados["empresas"][0]["detalhe"]:
            if bloco["chave"] == "questionarios":
                self.assertEqual(bloco["linhas"], [])


class QuestionariosPorUnidadeTests(TestCase):
    def setUp(self):
        agora = datetime(2026, 9, 1, tzinfo=tz.utc)
        Empresa.objects.create(codigo="1", nome="Cliente A")
        Unidade.objects.create(empresa_codigo="1", codigo="10", nome="Centro", nome_busca="CENTRO")
        Unidade.objects.create(empresa_codigo="1", codigo="11", nome="Norte", nome_busca="NORTE")
        for codigo, nome, publico, todos in (("1", "So Centro", [{"unidade": "Centro"}], False),
                                             ("2", "Das duas", [], True),
                                             ("3", "So Norte", [{"unidade": "Norte"}], False),
                                             ("4", "Sem publico", [], False)):
            Questionario.objects.create(empresa_codigo="1", codigo=codigo, nome=nome, data_inicio=date(2026, 8, int(codigo)),
                                        previsto=False, publico_alvo=publico, todos_funcionarios=todos,
                                        links_gerados=30, links_respondidos=20, primeira_vez_visto=agora, atualizado_em=agora)

    def linhas(self, **extra):
        dados = montar_relatorio(["1"], date(2026, 1, 1), date(2026, 9, 1), **extra)
        renderizar_relatorio(dados)
        bloco = next(b for b in dados["empresas"][0]["detalhe"] if b["chave"] == "questionarios")
        return {l["nome"]: [v for v, _ in l["celulas"]] for l in bloco["linhas"]}

    def test_empresa_inteira_nao_muda(self):
        self.assertEqual(list(self.linhas()), ["So Centro", "Das duas", "So Norte", "Sem publico"])
        self.assertEqual(self.linhas()["Das duas"], ["2", "30", "20", "67%"])

    def test_uma_unidade(self):
        self.assertEqual(self.linhas(escolhidas=["10"]), {
            "So Centro": ["1", "30", "20", "67%"],
            "Das duas": ["1", "Sem dado por unidade", "—", "—"]})

    def test_as_duas_unidades_tem_os_numeros(self):
        linhas = self.linhas(escolhidas=["10", "11"])
        self.assertEqual(list(linhas), ["So Centro", "Das duas", "So Norte"])
        self.assertEqual(linhas["Das duas"], ["2", "30", "20", "67%"])


class ResumoPorUnidadeTests(TestCase):
    def setUp(self):
        agora = datetime(2026, 9, 1, tzinfo=tz.utc)
        Empresa.objects.create(codigo="1", nome="Cliente A")
        Unidade.objects.create(empresa_codigo="1", codigo="10", nome="Centro", nome_busca="CENTRO")
        Unidade.objects.create(empresa_codigo="1", codigo="11", nome="Norte", nome_busca="NORTE")
        modulo = Modulo.objects.create(nome="Funcionários", codigo="193228", chave="x")
        for func, unidade in (("7", "10"), ("8", "11")):
            Foto.objects.create(modulo=modulo, empresa_codigo="1", chave=func, hash="h", visto_desde=agora, visto_ate=agora,
                                dados={"CODIGO": func, "CODIGOUNIDADE": unidade, "SITUACAO": "Ativo"})
        for seq, func, data in (("a", "7", date(2026, 2, 1)), ("b", "8", date(2026, 8, 30)), ("c", "8", date(2026, 8, 31))):
            Ficha.objects.create(empresa_codigo="1", sequencia_ficha=seq, funcionario_codigo=func, tipo_ficha="2",
                                 data_ficha=data, primeira_vez_visto=agora, atualizado_em=agora)
        Questionario.objects.create(empresa_codigo="1", codigo="2", nome="Das duas", data_inicio=date(2026, 8, 1), previsto=False,
                                    todos_funcionarios=True, links_gerados=30, links_respondidos=20,
                                    primeira_vez_visto=agora, atualizado_em=agora)

    def rel(self, **extra):
        dados = montar_relatorio(["1"], date(2026, 1, 1), date(2026, 9, 1), **extra)
        renderizar_relatorio(dados)
        return dados

    def modulo(self, dados, chave):
        return dados["empresas"][0]["modulos"][chave]

    def test_empresa_inteira_nao_muda(self):
        e = self.modulo(self.rel(), "exames")
        self.assertEqual((e["situacao"], e["qtd"]), ("ATIVO", 3))

    def test_panorama_so_da_unidade(self):
        dados = self.rel(escolhidas=["10"])
        e = self.modulo(dados, "exames")
        self.assertEqual((e["situacao"], e["qtd"], e["ultima"]), ("OCIOSO", 1, date(2026, 2, 1)))
        resumo = next(m for m in dados["resumo"]["por_modulo"] if m["chave"] == "exames")
        self.assertEqual((resumo["qtd"], resumo["ATIVO"], resumo["OCIOSO"]), (1, 0, 1))
        bloco = next(b for b in dados["empresas"][0]["detalhe"] if b["chave"] == "exames")
        self.assertEqual((bloco["rotulo"], bloco["ultima"]), ("Inativo", "01/02/2026"))
        self.assertEqual((dados["empresas"][0]["amplitude"], dados["empresas"][0]["vitalidade"]), (2, 1))

    def test_questionario_de_duas_unidades_conta_uma_vez(self):
        self.assertEqual(self.modulo(self.rel(escolhidas=["10", "11"]), "questionarios")["qtd"], 1)


class DocumentosPorUnidadeTests(TestCase):
    def setUp(self):
        self.agora = datetime(2026, 9, 1, tzinfo=tz.utc)
        Empresa.objects.create(codigo="1", nome="Cliente A")
        for codigo, nome, cnpj in (("10", "Unidade Centro", "11111111000111"), ("11", "Unidade Norte", "22222222000122")):
            Unidade.objects.create(empresa_codigo="1", codigo=codigo, nome=nome, nome_busca=nome.upper(), cnpj=cnpj)
            TreinamentoImplantacao.objects.create(ano=2026, cnpj=cnpj, instituicao=nome, modulo="exames", lido_em=self.agora)

    def documento(self, tipo, unidade, arquivo):
        Documento.objects.create(empresa_codigo="1", codigo_arquivo=arquivo, tipo_ged=tipo, unidade_codigo=unidade,
                                 data_upload=date(2026, 8, 1), primeira_vez_visto=self.agora, atualizado_em=self.agora)

    def secao(self, **extra):
        dados = montar_relatorio(["1"], date(2026, 1, 1), date(2026, 9, 1), **extra)
        renderizar_relatorio(dados)
        return dados["empresas"][0]

    def pgr(self, e):
        d = next(d for d in e["documentos"] if d["nome"].startswith("PGR"))
        return d["situacao"], d["unidades"]

    def test_documento_de_outra_unidade_nao_conta(self):
        self.documento("14", "11", "a")
        self.assertEqual(self.pgr(self.secao()), ("Documentação vigente", "1 de 2"))
        self.assertEqual(self.pgr(self.secao(escolhidas=["10"])), ("Documentação em atualização", "—"))

    def test_documento_da_empresa_vale_para_a_unidade(self):
        self.documento("14", "", "b")
        self.assertEqual(self.pgr(self.secao(escolhidas=["10"])), ("Documentação vigente", "Empresa toda"))

    def test_implantacao_so_das_escolhidas(self):
        self.assertEqual(len(self.secao()["implantacao"]["unidades"]), 2)
        e = self.secao(escolhidas=["10"])
        self.assertEqual([u["nome"] for u in e["implantacao"]["unidades"]], ["Unidade Centro"])
        self.assertEqual(e["implantacao"]["indicadores"]["unidades"], 1)


P = "&inicio=2026-01-01&fim=2026-09-01"


class PermissaoPorUnidadeTests(TestCase):
    def setUp(self):
        agora = datetime(2026, 9, 1, tzinfo=tz.utc)
        a = Empresa.objects.create(codigo="1", nome="Cliente A")
        Empresa.objects.create(codigo="2", nome="Cliente B")
        modulo = Modulo.objects.create(nome="Funcionários", codigo="193228", chave="x")
        unidades = {}
        for codigo, nome, cnpj, func in (("10", "Unidade ZZCENTRO", "11111111000111", "7"), ("11", "Unidade ZZNORTE", "22222222000122", "8")):
            unidades[codigo] = Unidade.objects.create(empresa_codigo="1", codigo=codigo, nome=nome, nome_busca=nome.upper(), cnpj=cnpj)
            Foto.objects.create(modulo=modulo, empresa_codigo="1", chave=func, hash="h", visto_desde=agora, visto_ate=agora,
                                dados={"CODIGO": func, "CODIGOUNIDADE": codigo, "SITUACAO": "Ativo"})
            Ficha.objects.create(empresa_codigo="1", sequencia_ficha=func, funcionario_codigo=func, tipo_ficha="2",
                                 data_ficha=date(2026, 8, 1), primeira_vez_visto=agora, atualizado_em=agora)
            Documento.objects.create(empresa_codigo="1", codigo_arquivo=func, tipo_ged="14", unidade_codigo=codigo,
                                     data_upload=date(2026, 8, 1), primeira_vez_visto=agora, atualizado_em=agora)
            TreinamentoImplantacao.objects.create(ano=2026, cnpj=cnpj, instituicao=nome, modulo="exames", lido_em=agora)
            Questionario.objects.create(empresa_codigo="1", codigo=codigo, nome="Questionario " + nome, data_inicio=date(2026, 8, 1),
                                        previsto=False, publico_alvo=[{"unidade": nome}], links_gerados=5, links_respondidos=1,
                                        primeira_vez_visto=agora, atualizado_em=agora)
        diretor = User.objects.create_user("diretor", password="x")
        PerfilAcesso.objects.create(usuario=diretor, telas=TELAS_ANTIGAS).unidades.add(unidades["10"])
        equipe = User.objects.create_user("equipe", password="x")
        PerfilAcesso.objects.create(usuario=equipe, todas_empresas=True, telas=TELAS_ANTIGAS)

    def status(self, consulta, caminho=""):
        return self.client.get(f"/api/relatorio/{caminho}?{consulta}{P}").status_code

    def test_quem_so_ve_uma_unidade_recebe_so_ela(self):
        entrar_como(self.client, "diretor")
        for consulta in ("empresas=1", "empresas=1&unidades=10", "empresas=1&unidades=,"):
            for caminho in ("", "html/"):
                r = self.client.get(f"/api/relatorio/{caminho}?{consulta}{P}")
                texto = r.content.decode()
                self.assertEqual(r.status_code, 200, consulta)
                self.assertIn("ZZCENTRO", texto, consulta)
                self.assertNotIn("ZZNORTE", texto, consulta)
        self.assertEqual(self.client.get(f"/api/relatorio/?empresas=1{P}").json()["empresas"][0]["vidas"]["ativos"], 1)
        self.assertEqual(self.client.get(f"/api/relatorio/pdf/?empresas=1{P}").status_code, 200)

    def test_quem_so_ve_uma_unidade_nao_pede_outra(self):
        entrar_como(self.client, "diretor")
        for consulta in ("empresas=1&unidades=11", "empresas=1&unidades=10,11", "empresas=2", "empresas=1,2", "empresas=999"):
            for caminho in ("", "html/", "pdf/"):
                self.assertEqual(self.status(consulta, caminho), 404, consulta + caminho)

    def test_equipe(self):
        entrar_como(self.client, "equipe")
        r = self.client.get(f"/api/relatorio/html/?empresas=1{P}").content.decode()
        self.assertTrue("ZZCENTRO" in r and "ZZNORTE" in r)
        r = self.client.get(f"/api/relatorio/html/?empresas=1&unidades=11{P}").content.decode()
        self.assertTrue("ZZNORTE" in r and "ZZCENTRO" not in r)
        self.assertEqual(self.status("empresas=1,2"), 200)
        self.assertEqual(self.status("empresas=1,2&unidades=10"), 400)


class TituloPorUnidadeTests(TestCase):
    def setUp(self):
        Empresa.objects.create(codigo="1", nome="Cliente A")
        for codigo, nome in (("10", "Centro"), ("11", "Norte")):
            Unidade.objects.create(empresa_codigo="1", codigo=codigo, nome=nome, nome_busca=nome.upper())
        equipe = User.objects.create_user("equipe", password="x")
        PerfilAcesso.objects.create(usuario=equipe, todas_empresas=True, telas=TELAS_ANTIGAS)

    def html(self, **extra):
        return renderizar_relatorio(montar_relatorio(["1"], date(2026, 1, 1), date(2026, 9, 1), **extra))

    def test_titulo_diz_as_unidades(self):
        html = self.html(escolhidas=["11", "10"])
        self.assertIn("Unidades deste relatório: <b>Centro · Norte</b>", html)
        self.assertIn("os números de cada unidade escolhida", html)
        self.assertNotIn("o resumo da empresa no período", html)

    def test_empresa_inteira_nao_muda(self):
        html = self.html()
        self.assertNotIn("Unidades deste relatório", html)
        self.assertIn("o resumo da empresa no período", html)

    def test_unidade_que_nao_existe(self):
        entrar_como(self.client, "equipe")
        self.assertEqual(self.client.get("/api/relatorio/?empresas=1&unidades=99").status_code, 404)
        self.assertEqual(self.client.get("/api/relatorio/?empresas=1&unidades=10").status_code, 200)


class ListaDeUnidadesTests(TestCase):
    def setUp(self):
        Empresa.objects.create(codigo="1", nome="Cliente A")
        Empresa.objects.create(codigo="2", nome="Cliente B")
        centro = Unidade.objects.create(empresa_codigo="1", codigo="10", nome="Centro", nome_busca="CENTRO")
        Unidade.objects.create(empresa_codigo="1", codigo="11", nome="Norte", nome_busca="NORTE")
        Unidade.objects.create(empresa_codigo="1", codigo="12", nome="Fechada", nome_busca="FECHADA", ativa=False)
        diretor = User.objects.create_user("diretor", password="x")
        PerfilAcesso.objects.create(usuario=diretor, telas=["relatorio"]).unidades.add(centro)
        equipe = User.objects.create_user("equipe", password="x")
        PerfilAcesso.objects.create(usuario=equipe, todas_empresas=True, telas=TELAS_ANTIGAS)
        sem = User.objects.create_user("sem", password="x")
        PerfilAcesso.objects.create(usuario=sem, todas_empresas=True, telas=["exames"])

    def pedir(self, usuario, empresa):
        entrar_como(self.client, usuario)
        return self.client.get("/api/relatorio/unidades/?empresa=" + empresa)

    def test_cada_um_ve_as_suas(self):
        self.assertEqual([u["codigo"] for u in self.pedir("equipe", "1").json()["unidades"]], ["10", "11"])
        r = self.pedir("diretor", "1").json()
        self.assertEqual((r["acesso"], r["unidades"]), ("unidades", [{"codigo": "10", "nome": "Centro"}]))

    def test_sem_acesso(self):
        self.assertEqual(self.pedir("diretor", "2").status_code, 404)
        self.assertEqual(self.pedir("equipe", "").status_code, 404)
        self.assertEqual(self.pedir("sem", "1").status_code, 403)
