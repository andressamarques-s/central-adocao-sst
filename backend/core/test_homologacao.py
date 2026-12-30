"""Telas de treinamento e ficha de homologação da unidade, com os dados gravados."""
import tempfile
from datetime import date, timedelta
from io import StringIO

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from core.adocao import hoje
from core.models import (DispensaTreinamento, Empresa, PerfilAcesso, PerfilPermissoes, RegistroTreinamento, Treinamento,
                         TreinamentoImplantacao, Unidade)

API = "/api/homologacao/"
TODAS = {"registro_treinamento": ["consulta", "inclusao"], "consulta_treinamentos": ["consulta", "exclusao", "exportar"],
         "ficha_unidade": ["consulta", "inclusao", "exclusao"]}


def pessoa(login, permissoes=None, **campos):
    usuario = User.objects.create_user(login, password="x", first_name=login.title())
    PerfilAcesso.objects.create(usuario=usuario, todas_empresas=campos.pop("todas_empresas", True),
                                permissoes=TODAS if permissoes is None else permissoes, **campos)
    return usuario


def cliente(usuario):
    cli = APIClient()
    cli.force_login(User.objects.get(pk=usuario.pk))
    return cli


class Base(TestCase):
    def setUp(self):
        self.empresa = Empresa.objects.create(codigo="1", nome="Associação Exemplo")
        self.unidade = Unidade.objects.create(empresa_codigo="1", codigo="10", nome="Sede Exemplo", nome_busca="SEDE EXEMPLO",
                                              cnpj="11.111.111/0001-11")
        self.suporte = cliente(pessoa("marina", area="suporte"))
        self.treinamento = Treinamento.objects.get(modulo="exames")
        self.onde = {"empresa": "1", "unidade": "10"}

    def registrar(self, cli=None, **dados):
        corpo = {**self.onde, "treinamento": self.treinamento.pk, "data": str(hoje()), "instrutor": "Marina",
                 "participantes": ["Ana Lima", "  ana   lima ", "Caio"], "tipo": "novo", **dados}
        return (cli or self.suporte).post(API + "registrar/", corpo, format="json")

    def ficha(self):
        return self.suporte.get(API + "ficha/", self.onde).json()


class TreinamentoTests(Base):
    def test_o_cadastro_comeca_com_os_nove_da_planilha(self):
        self.assertEqual(Treinamento.objects.count(), 9)

    def test_registra_consulta_e_cancela_sem_apagar(self):
        self.assertEqual(self.registrar().status_code, 201)
        linha = self.suporte.get(API + "treinamentos/").json()[0]
        self.assertEqual((linha["unidade"], linha["participantes"], linha["registrado_por"]),
                         ("Sede Exemplo", ["Ana Lima", "Caio"], "Marina"))  # nome repetido entra uma vez
        self.assertEqual(self.suporte.delete(API + f"treinamentos/{linha['id']}/").status_code, 204)
        self.assertEqual(self.suporte.get(API + "treinamentos/").json(), [])
        self.assertEqual(RegistroTreinamento.objects.get().cancelado_por.username, "marina")

    def test_recusa_dados_incompletos_ou_data_futura(self):
        for erro in ({"unidade": "99"}, {"treinamento": ""}, {"data": str(hoje() + timedelta(days=1))},
                     {"participantes": []}, {"instrutor": ""}):
            self.assertEqual(self.registrar(**erro).status_code, 400, erro)
        self.assertFalse(RegistroTreinamento.objects.exists())

    def test_revisao_sabe_quem_ja_fez_na_unidade(self):
        self.registrar()
        pedido = {"empresa": "1", "unidades": "10", "treinamento": self.treinamento.pk}
        dados = self.suporte.get(API + "registrar/", pedido).json()["por_unidade"]["10"]
        self.assertEqual((dados["ja_treinados"], dados["sem_nomes"]), (["ANA LIMA", "CAIO"], False))

    def test_varias_unidades_cada_uma_com_seus_participantes(self):
        Unidade.objects.create(empresa_codigo="1", codigo="11", nome="Filial", nome_busca="FILIAL")
        lista = [{"unidade": "10", "participantes": ["Ana Lima"]}, {"unidade": "11", "participantes": ["Caio", "Bia"]}]
        resposta = self.registrar(unidades=lista)
        self.assertEqual((resposta.status_code, len(resposta.json()["ids"])), (201, 2))
        self.assertEqual({r.unidade_codigo: r.participantes for r in RegistroTreinamento.objects.all()},
                         {"10": ["Ana Lima"], "11": ["Caio", "Bia"]})

    def test_varias_unidades_ou_salva_todas_ou_nenhuma(self):
        Unidade.objects.create(empresa_codigo="1", codigo="11", nome="Filial", nome_busca="FILIAL")
        boa = {"unidade": "10", "participantes": ["Ana Lima"]}
        for outra in ({"unidade": "11", "participantes": []}, {"unidade": "99", "participantes": ["Caio"]}, boa, "11"):
            self.assertEqual(self.registrar(unidades=[boa, outra]).status_code, 400, outra)
        self.assertEqual(self.registrar(unidades=[]).status_code, 400)
        self.assertFalse(RegistroTreinamento.objects.exists())


class AcessoTests(Base):
    def test_cliente_nunca_e_equipe_so_com_a_tela_liberada(self):
        de_fora = pessoa("cliente", todas_empresas=False)
        de_fora.perfil_acesso.empresas.add(self.empresa)
        for rota in ("opcoes/", "treinamentos/", "ficha/?empresa=1&unidade=10", "unidades/?empresa=1"):
            self.assertEqual(cliente(de_fora).get(API + rota).status_code, 403, rota)
        sem_tela = cliente(pessoa("outra", permissoes={"inicio": ["consulta"]}))
        self.assertEqual(sem_tela.get(API + "opcoes/").status_code, 403)

    def test_so_consulta_nao_registra(self):
        so_ve = cliente(pessoa("leitura", permissoes={"registro_treinamento": ["consulta"], "ficha_unidade": ["consulta"]}))
        self.assertEqual(self.registrar(so_ve).status_code, 403)
        marcar = {**self.onde, "frente": "exames", "passo": "periodicos"}
        self.assertEqual(so_ve.post(API + "passos/", marcar, format="json").status_code, 403)
        self.assertEqual(so_ve.get(API + "ficha/", self.onde).status_code, 200)

    def test_a_area_vem_do_perfil_e_vai_na_sessao(self):
        perfil = PerfilPermissoes.objects.create(nome="Enfermagem", area="enfermeira", permissoes=TODAS)
        enfermagem = cliente(pessoa("camila", permissoes={}, perfil_permissoes=perfil))
        self.assertEqual(enfermagem.get("/api/sessao/").json()["area"], "enfermeira")
        resposta = enfermagem.post(API + "passos/", {**self.onde, "frente": "exames", "passo": "periodicos", "area": "analista"},
                                   format="json")
        self.assertEqual(resposta.status_code, 201)
        passo = self.ficha()["passos"][0]  # a área é sempre a de quem marcou
        self.assertEqual((passo["area"], passo["autor"]), ("enfermeira", "Camila"))


class FichaTests(Base):
    def test_opcional_nao_se_aplica_e_dispensa_ficam_fora_da_exigencia(self):
        Treinamento.objects.filter(modulo="epi").update(sede=Treinamento.OPCIONAL)
        Treinamento.objects.filter(modulo="meusoc").update(sede=Treinamento.NAO_SE_APLICA)
        Treinamento.objects.filter(modulo="evidencias").update(ativo=False)
        DispensaTreinamento.objects.create(treinamento=Treinamento.objects.get(modulo="carga"), empresa_codigo="1", unidade_codigo="10")
        ficha = self.ficha()
        self.assertEqual((ficha["obrigatorios"], len(ficha["treinamentos"])), (5, 6))
        self.empresa.tipo = "hospital"
        self.empresa.save()
        self.assertEqual(self.ficha()["obrigatorios"], 7)  # no hospital, EPI e MeuSOC continuam obrigatórios

    def test_nivel_pipeline_e_cancelamento(self):
        postar = lambda **d: self.suporte.post(API + "registros/", {**self.onde, "nota": "conversa", **d}, format="multipart")
        self.assertEqual(postar(nota="").status_code, 400)
        self.assertEqual(postar(acao="voltar").status_code, 400)
        postar(acao="nivel", valor=3)
        postar(acao="avancar")
        postar(acao="nota", metodo="Ligação")
        ficha = self.ficha()
        self.assertEqual((ficha["nivel"], ficha["pipeline"], [r["tipo"] for r in ficha["registros"]]),
                         (3, 1, ["atividade", "pipeline", "nivel"]))
        self.suporte.delete(API + f"registros/{ficha['registros'][1]['id']}/")
        self.assertEqual(self.ficha()["pipeline"], 0)  # cancelado o avanço, volta ao anterior

    def test_anexo_so_de_tipo_permitido_e_baixado_como_arquivo(self):
        with tempfile.TemporaryDirectory() as pasta, override_settings(ANEXOS_DIR=pasta):
            enviar = lambda nome: self.suporte.post(API + "registros/", {
                **self.onde, "nota": "segue", "anexos": [SimpleUploadedFile(nome, b"conteudo")]}, format="multipart")
            self.assertEqual(enviar("pagina.html").status_code, 400)
            self.assertFalse(self.ficha()["registros"])
            self.assertEqual(enviar("resumo.pdf").status_code, 201)
            anexo = self.ficha()["registros"][0]["anexos"][0]
            resposta = self.suporte.get(API + f"anexos/{anexo['id']}/")
            self.assertEqual((resposta.status_code, b"".join(resposta.streaming_content)), (200, b"conteudo"))
            self.assertIn("attachment", resposta["Content-Disposition"])
            sem_tela = cliente(pessoa("curiosa", permissoes={"registro_treinamento": ["consulta"]}))
            self.assertEqual(sem_tela.get(API + f"anexos/{anexo['id']}/").status_code, 403)


class PlanilhaTests(Base):
    def linha(self, modulo, **campos):
        TreinamentoImplantacao.objects.create(ano=2026, cnpj="11111111000111", instituicao="Sede Exemplo", modulo=modulo,
                                              lido_em="2026-12-01T00:00:00Z", **campos)

    def importar(self, *args):
        saida = StringIO()
        call_command("importar_treinamentos_planilha", *args, stdout=saida)
        return saida.getvalue()

    def test_importa_uma_vez_e_simular_nao_grava(self):
        self.linha("exames", data_realizacao=date(2026, 3, 10), responsavel_realizacao="Pessoa")
        self.linha("epi", situacao_planilha="Não se aplica")
        self.assertIn("trazidos: 1", self.importar("--simular"))
        self.assertFalse(RegistroTreinamento.objects.exists())
        self.importar()
        self.assertIn("trazidos: 0 (já estavam no sistema: 1)", self.importar())
        self.assertEqual((RegistroTreinamento.objects.get().da_planilha, DispensaTreinamento.objects.count()), (True, 1))

    def test_registro_no_sistema_conta_na_implantacao(self):
        self.linha("exames", data_prevista=date(2026, 1, 5))
        item = lambda: self.suporte_total().get("/api/implantacao/").json()["unidades"][0]["modulos"][0]
        self.assertEqual(item()["situacao"], "ATRASADO")
        self.registrar()
        self.assertEqual(item()["situacao"], "REALIZADO")

    def suporte_total(self):
        return cliente(pessoa(f"imp{User.objects.count()}", permissoes={"implantacao": ["consulta"]}))
