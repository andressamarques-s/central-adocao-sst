"""
Testes do comando migrar_planilha (passo 2).

Contrato (core/management/commands/migrar_planilha.py):
  planejar(linhas) -> plano   : só LÊ o banco, nunca grava. `linhas` é uma lista de dicts (ver `linha()` abaixo).
  aplicar(plano)              : grava tudo em transaction.atomic(). Idempotente (rodar 2x não duplica).
  plano["nao_encontradas"]    : lista das linhas cuja unidade não existe no SOC.

Rode com:  python manage.py test core.test_contatos_migracao
"""
from django.test import TestCase

from .management.commands.migrar_planilha import aplicar, planejar
from .models import Empresa, Funcao, LogContato, Pessoa, Uniao, Unidade, Vinculo
from .unidades import nome_busca


def linha(**extra):
    """Uma linha da planilha antiga já lida (é o que ler_planilha() devolve)."""
    base = {
        "aba": "BASE_DADOS", "uniao": "UX1", "associacao": "AX1", "unidade": "Colégio A", "cnpj": "",
        "telefone_unidade": "", "nome": "Maria Souza", "funcao": "Diretora",
        "telefone_contato": "(11) 91234-5678", "email": "maria@exemplo.org", "status": "Ativo",
    }
    base.update(extra)
    return base


class MigrarPlanilhaTests(TestCase):
    def setUp(self):
        # Empresa do SOC = Associação da planilha
        Empresa.objects.create(codigo="1", nome="AX1")
        # nome_busca da Unidade é MAIÚSCULO sem acento (core.unidades.nome_busca); o de Pessoa/Uniao/Funcao é minúsculo
        self.a = Unidade.objects.create(empresa_codigo="1", codigo="10", nome="Colégio A",
                                        nome_busca=nome_busca("Colégio A"), cnpj="11.222.333/0001-81")
        self.b = Unidade.objects.create(empresa_codigo="1", codigo="20", nome="Colégio B",
                                        nome_busca=nome_busca("Colégio B"), cnpj="")

    def test_dry_run_nao_grava(self):
        plano = planejar([linha()])
        self.assertTrue(plano)  # devolveu um plano...
        for modelo in (Pessoa, Vinculo, Uniao, Funcao, LogContato):  # ...mas nada foi gravado
            self.assertEqual(modelo.objects.count(), 0, modelo.__name__)

    def test_mesmo_email_em_duas_unidades(self):
        linhas = [linha(unidade="Colégio A"), linha(unidade="Colégio B")]
        aplicar(planejar(linhas))
        self.assertEqual(Pessoa.objects.count(), 1)
        self.assertEqual(Vinculo.objects.count(), 2)
        self.assertEqual(Pessoa.objects.get().email, "maria@exemplo.org")

    def test_unidade_inexistente_fica_fora(self):
        plano = planejar([linha(unidade="Escola que não existe"), linha(unidade="Colégio A", email="b@x.org")])
        self.assertEqual(len(plano["nao_encontradas"]), 1)
        aplicar(plano)
        self.assertEqual(Vinculo.objects.count(), 1)  # só a unidade que existe
        self.assertEqual(Unidade.objects.count(), 2)  # nunca cria unidade

    def test_casa_pelo_cnpj_mesmo_com_nome_diferente(self):
        plano = planejar([linha(unidade="Nome escrito diferente", cnpj="11222333000181")])
        self.assertEqual(plano["nao_encontradas"], [])
        aplicar(plano)
        self.assertEqual(Vinculo.objects.get().unidade, self.a)

    def test_mesmo_cnpj_em_duas_empresas_desempata_pela_sigla(self):
        outra = Empresa.objects.create(codigo="2", nome="XYZ/SEDE")
        Unidade.objects.create(empresa_codigo=outra.codigo, codigo="1", nome="Colégio A",
                               nome_busca=nome_busca("Colégio A"), cnpj="11.222.333/0001-81")
        plano = planejar([linha(unidade="Colégio A", cnpj="11222333000181")])  # associação "AX1" -> empresa 1
        self.assertEqual(plano["ambiguas"], [])
        aplicar(plano)
        self.assertEqual(Vinculo.objects.get().unidade, self.a)

    def test_ambiguo_vai_para_revisao_e_nao_liga(self):
        outra = Empresa.objects.create(codigo="2", nome="AX1/EDUC")  # também começa com a sigla "AX1"
        Unidade.objects.create(empresa_codigo=outra.codigo, codigo="1", nome="Colégio A",
                               nome_busca=nome_busca("Colégio A"), cnpj="11.222.333/0001-81")
        plano = planejar([linha(unidade="Colégio A", cnpj="11222333000181")])
        self.assertEqual(len(plano["ambiguas"]), 1)
        self.assertEqual(plano["nao_encontradas"], [])
        aplicar(plano)
        self.assertEqual(Vinculo.objects.count(), 0)

    def test_rodar_duas_vezes_nao_duplica(self):
        linhas = [linha(unidade="Colégio A"), linha(unidade="Colégio B")]
        aplicar(planejar(linhas))
        pessoas, vinculos, logs = Pessoa.objects.count(), Vinculo.objects.count(), LogContato.objects.count()
        aplicar(planejar(linhas))
        self.assertEqual(Pessoa.objects.count(), pessoas)
        self.assertEqual(Vinculo.objects.count(), vinculos)
        self.assertEqual(LogContato.objects.count(), logs)  # nada novo, nada registrado de novo
