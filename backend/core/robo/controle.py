"""
Controle do robô: o vigia que percebe quando ele travou e a marca de "esperando o captcha".

Vigia: uma chamada ao Chrome travado pode nunca voltar (08/12/2026: 20 minutos sem uma linha nova). O robô avisa que
está andando com sinal(); sem sinal por tempo demais, o vigia fecha o Chrome. A chamada presa passa a dar erro e a
recuperação normal abre um Chrome novo (navegador.Aba).

Captcha: o robô nunca resolve. Ele deixa o Chrome aberto e grava a marca; o site avisa a equipe e o agendamento
confere de hora em hora se alguém já entrou, sem recarregar a página de login (isso pediria outro captcha).
"""
import json
import threading
import time
from pathlib import Path

from django.conf import settings
from django.utils import timezone

LIMITE_SEM_SINAL = 15 * 60  # segundos (era 10 min até 18/12/2026: fechar o Chrome cedo força outro login)
_ultimo_sinal = time.monotonic()


def sinal():
    global _ultimo_sinal
    _ultimo_sinal = time.monotonic()


class Vigia:
    """with Vigia(ao_travar): ... Chama ao_travar() se passar `limite` segundos sem sinal()."""

    def __init__(self, ao_travar, limite=LIMITE_SEM_SINAL, intervalo=15):
        self.ao_travar, self.limite, self.intervalo = ao_travar, limite, intervalo
        self._fim = threading.Event()
        self._thread = threading.Thread(target=self._vigiar, daemon=True)

    def _vigiar(self):
        while not self._fim.wait(self.intervalo):
            if time.monotonic() - _ultimo_sinal > self.limite:
                sinal()  # dá o mesmo prazo para a recuperação antes de agir de novo
                self.ao_travar()

    def __enter__(self):
        sinal()
        self._thread.start()
        return self

    def __exit__(self, *erro):
        self._fim.set()


def _marca():
    return Path(settings.BASE_DIR) / "logs" / "robo_captcha.json"


def marcar_captcha(relatorios):
    """Guarda desde quando o robô espera e o que faltou ler."""
    _marca().parent.mkdir(exist_ok=True)
    _marca().write_text(json.dumps({"desde": timezone.now().isoformat(), "relatorios": list(relatorios)}))


def captcha_pendente():
    """
    {"desde": datetime, "relatorios": [...]} se o robô está esperando uma pessoa, senão None. Só vale no mesmo dia: na
    manhã seguinte a rotina começa do zero.
    """
    try:
        dados = json.loads(_marca().read_text())
        desde = timezone.datetime.fromisoformat(dados["desde"])
    except (OSError, ValueError, KeyError, TypeError):
        return None
    if timezone.localtime(desde).date() != timezone.localdate():
        return None
    return {"desde": desde, "relatorios": dados.get("relatorios") or []}


def limpar_captcha():
    _marca().unlink(missing_ok=True)
