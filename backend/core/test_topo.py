"""Barra do topo: foto da própria pessoa e pesquisa de empresas e unidades."""
from io import BytesIO

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from PIL import Image

from .models import Empresa, FotoUsuario, Unidade
from .test_homologacao import cliente, pessoa
from .unidades import nome_busca

ACOMPANHAMENTO = {"adocao": ["consulta"]}


def imagem(formato="JPEG", tamanho=(600, 400), **extra):
    saida = BytesIO()
    Image.new("RGB", tamanho, "navy").save(saida, formato, **extra)
    return SimpleUploadedFile("foto." + formato.lower(), saida.getvalue())


class FotoTests(TestCase):
    def setUp(self):
        self.eu = cliente(pessoa("eu"))
        self.outra = cliente(pessoa("outra"))

    def test_guarda_pequena_sem_dados_escondidos_e_so_para_a_dona(self):
        exif = Image.Exif()
        exif[0x010F] = "Aparelho de teste"
        self.assertEqual(self.eu.post("/api/foto/", {"foto": imagem(exif=exif)}, format="multipart").status_code, 200)
        with Image.open(BytesIO(self.eu.get("/api/foto/").content)) as guardada:
            self.assertEqual((guardada.format, guardada.size, dict(guardada.getexif())), ("JPEG", (160, 160), {}))
        self.assertEqual(self.outra.get("/api/foto/").status_code, 404)
        self.assertIsNotNone(self.eu.get("/api/sessao/").json()["foto"])
        self.assertIsNone(self.outra.get("/api/sessao/").json()["foto"])

    def test_trocar_e_apagar(self):
        self.eu.post("/api/foto/", {"foto": imagem()}, format="multipart")
        self.eu.post("/api/foto/", {"foto": imagem("PNG")}, format="multipart")
        self.assertEqual(FotoUsuario.objects.count(), 1)
        self.assertEqual(self.eu.delete("/api/foto/").status_code, 204)
        self.assertEqual(self.eu.get("/api/foto/").status_code, 404)

    def test_recusa_o_que_nao_e_foto(self):
        for arquivo in (SimpleUploadedFile("foto.jpg", b"isto nao e imagem"), imagem("GIF"),
                        SimpleUploadedFile("foto.jpg", b"x" * (5 * 1024 * 1024 + 1))):
            resposta = self.eu.post("/api/foto/", {"foto": arquivo}, format="multipart")
            self.assertEqual(resposta.status_code, 400, arquivo.name)
        self.assertEqual(self.eu.post("/api/foto/", {}, format="multipart").status_code, 400)
        self.assertEqual(FotoUsuario.objects.count(), 0)


class PesquisaTests(TestCase):
    def setUp(self):
        Empresa.objects.create(codigo="1", nome="Associação Norte")
        Empresa.objects.create(codigo="2", nome="Associação Sul")
        for empresa, codigo, nome, ativa in (("1", "10", "Colégio Modelo", True), ("1", "11", "Colégio Fechado", False),
                                             ("2", "20", "Colégio Vizinho", True), ("2", "21", "Colégio Outro", True)):
            Unidade.objects.create(empresa_codigo=empresa, codigo=codigo, nome=nome, nome_busca=nome_busca(nome), ativa=ativa)

    def buscar(self, quem, termo):
        dados = quem.get("/api/pesquisa/", {"q": termo}).json()
        return [e["nome"] for e in dados["empresas"]], [u["nome"] for u in dados["unidades"]]

    def test_acha_sem_acento_e_ignora_unidade_inativa(self):
        equipe = cliente(pessoa("equipe", ACOMPANHAMENTO))
        self.assertEqual(self.buscar(equipe, "colegio"), ([], ["Colégio Modelo", "Colégio Outro", "Colégio Vizinho"]))
        self.assertEqual(self.buscar(equipe, "associacao s"), (["Associação Sul"], []))
        self.assertEqual(self.buscar(equipe, "c"), ([], []))

    def test_so_mostra_o_que_a_pessoa_pode_abrir(self):
        cliente_de_fora = pessoa("fora", ACOMPANHAMENTO, todas_empresas=False)
        cliente_de_fora.perfil_acesso.unidades.add(Unidade.objects.get(codigo="20"))
        self.assertEqual(self.buscar(cliente(cliente_de_fora), "colegio"), ([], ["Colégio Vizinho"]))
        self.assertEqual(self.buscar(cliente(cliente_de_fora), "associacao"), (["Associação Sul"], []))

    def test_sem_a_tela_de_acompanhamento_nao_devolve_nada(self):
        sem = pessoa("sem", {"epi": ["consulta"]}, todas_empresas=False)
        sem.perfil_acesso.empresas.add(Empresa.objects.get(codigo="1"))
        self.assertEqual(self.buscar(cliente(sem), "colegio"), ([], []))
