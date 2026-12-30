"""Comando de conferência do "Parecer pendente" da tela Exames: só números, separados pelo motivo."""
from datetime import timedelta
from io import StringIO

from django.core.management import call_command
from django.test import TestCase
from django.utils import timezone

from core.adocao import hoje
from core.models import Empresa, ExameDaFicha, Ficha, ParecerFicha


class ConferirPendenciasTests(TestCase):
    def test_separa_pelo_motivo_sem_dado_pessoal(self):
        Empresa.objects.create(codigo="1", nome="Alfa", ativo=True)
        agora, dia = timezone.now(), hoje() - timedelta(days=10)
        base = dict(empresa_codigo="1", primeira_vez_visto=agora, atualizado_em=agora)
        for seq, parecer, data_parecer in (("a", None, None), ("b", "Pendente", dia), ("c", "Apto para Função", None),
                                           ("d", "Apto para Função", dia)):
            Ficha.objects.create(sequencia_ficha=seq, funcionario_codigo="77", tipo_ficha="2", data_ficha=dia, **base)
            ExameDaFicha.objects.create(sequencia_resultado="r" + seq, sequencia_ficha=seq, data_ficha=dia, data_exame=dia,
                                        nome_exame="Exame clínico", **base)
            if parecer:
                ParecerFicha.objects.create(sequencia_ficha=seq, data_ficha=data_parecer, parecer=parecer, **base)
        saida = StringIO()
        call_command("conferir_pendencias_exames", stdout=saida)
        texto = saida.getvalue()
        self.assertIn("Parecer pendente (card): 3", texto)
        self.assertIn("1  Ficha não aparece no Parecer por atendimento (222203)", texto)
        self.assertIn("1  No 222203 o parecer está como: Pendente", texto)
        self.assertIn("1  Parecer existe, mas com outra data de ficha (Apto para Função)", texto)
        self.assertNotIn("77", texto.replace("Parecer", ""))  # código do funcionário não aparece
