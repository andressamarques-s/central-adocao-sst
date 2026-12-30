"""Lista de uniões na Administração: incluir e corrigir o nome (o SOC não tem união)."""
from django.contrib.auth.models import User
from django.test import TestCase

from .models import Uniao


class AdminUniaoTests(TestCase):
    def setUp(self):
        self.client.force_login(User.objects.create_superuser("admin", password="x"))

    def incluir(self, nome):
        return self.client.post("/admin/core/uniao/add/", {"nome": nome})

    def test_incluir_em_maiusculas_sem_repetir(self):
        self.assertEqual(self.incluir("ux1").status_code, 302)
        self.assertEqual(self.incluir(" Ux1 ").status_code, 200)  # volta à tela com o aviso
        self.assertEqual(list(Uniao.objects.values_list("nome", flat=True)), ["UX1"])

    def test_as_listas_abrem_e_nao_se_apaga_uniao(self):
        self.incluir("UX1")
        for endereco in ("uniao", "empresa", "unidade"):
            self.assertEqual(self.client.get(f"/admin/core/{endereco}/").status_code, 200)
        self.assertEqual(self.client.get(f"/admin/core/uniao/{Uniao.objects.get().pk}/delete/").status_code, 403)
