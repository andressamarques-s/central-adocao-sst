from types import SimpleNamespace

from django.test import SimpleTestCase, override_settings

from . import envio_conciliacao

ACESSOS = {"enfermagem": {"BACKEND": "django.core.mail.backends.locmem.EmailBackend"}}
CAIXAS = {"convocacao": "", "enfermagem": "Enf2@clinica.org.br"}


@override_settings(MAILERS=ACESSOS, CAIXAS_EMAIL=CAIXAS)
class RemetentesTest(SimpleTestCase):
    def test_so_caixa_com_acesso_e_endereco_tem_chave(self):
        usuario = SimpleNamespace(email="")
        # a convocação não tem acesso nem endereço: não aparece; a enfermagem tem os dois
        self.assertEqual(envio_conciliacao.remetentes(usuario), [{"email": "Enf2@clinica.org.br", "chave": True, "origem": "caixa"}])

    def test_email_do_perfil_entra_sem_chave(self):
        lista = envio_conciliacao.remetentes(SimpleNamespace(email="suporte@clinica.org.br"))
        self.assertEqual(lista[-1], {"email": "suporte@clinica.org.br", "chave": False, "origem": "perfil"})
        self.assertIsNone(envio_conciliacao.acesso_do_remetente("suporte@clinica.org.br"))

    def test_perfil_igual_a_uma_caixa_usa_a_chave_dela(self):
        lista = envio_conciliacao.remetentes(SimpleNamespace(email="ENF2@clinica.org.br"))
        self.assertEqual(len(lista), 1)  # não duplica
        self.assertEqual(envio_conciliacao.acesso_do_remetente("enf2@CLINICA.org.br"), "enfermagem")

    @override_settings(MAILERS={}, CAIXAS_EMAIL=CAIXAS)
    def test_endereco_sem_acesso_configurado_nao_tem_chave(self):
        self.assertEqual(envio_conciliacao.caixas(), {})
        self.assertEqual(envio_conciliacao.remetentes(SimpleNamespace(email="")), [])


class ListasTest(SimpleTestCase):
    def setUp(self):
        base = {"empresa_codigo": "1", "unidade_codigo": "10", "observacao": ""}
        self.resultado = {
            "avisar": [{**base, "nome": "A"}, {**base, "nome": "B", "observacao": "Nome repetido: 2 cadastros"}, {**base, "unidade_codigo": "20", "nome": "C"},
                       {**base, "empresa_codigo": "2", "nome": "D"}],
            "avulso": [{**base, "nome": "E"}],
        }
        self.inativados = [{**base, "nome": "F"}]

    def nomes(self, lista, unidade=None):
        divergentes, inativados = envio_conciliacao.da_lista(self.resultado, lista, self.inativados, "1", unidade)
        return sorted(d["nome"] for d in divergentes + inativados)

    def test_empresa_inteira_com_o_nome_repetido_no_texto(self):
        self.assertEqual(self.nomes(1), ["A", "B", "C"])

    def test_so_a_unidade(self):
        self.assertEqual(self.nomes(1, "10"), ["A", "B"])
        self.assertEqual(self.nomes(1, "20"), ["C"])

    def test_anexo_e_o_arquivo_do_zip_com_tudo_da_empresa(self):
        divergentes, inativados = envio_conciliacao.do_zip(self.resultado, self.inativados, "1")
        self.assertEqual(sorted(d["nome"] for d in divergentes), ["A", "B", "C", "E"])  # inclui o nome repetido (B); D é de outra empresa
        self.assertEqual([f["nome"] for f in inativados], ["F"])

    def test_anexo_da_unidade_so_tem_a_unidade(self):
        divergentes, inativados = envio_conciliacao.do_zip(self.resultado, self.inativados, "1", "20")
        self.assertEqual([d["nome"] for d in divergentes], ["C"])
        self.assertEqual(inativados, [])

    def test_nome_do_anexo_igual_ao_do_zip(self):
        self.assertEqual(envio_conciliacao.nome_arquivo("ABC - Empresa", "42"), "ABC - Empresa (42).xlsx")
        self.assertEqual(envio_conciliacao.nome_arquivo("ABC - Empresa", "42", "Unidade 1"), "ABC - Empresa - Unidade 1 (42).xlsx")

    def test_cada_lista_e_um_email(self):
        self.assertEqual(self.nomes(2), ["E"])
        self.assertEqual(self.nomes(3), ["F"])
