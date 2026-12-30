"""
Trava simples entre processos: impede que o agendamento comece uma rodada por cima de outra que ainda não terminou
(dois robôs no mesmo Chrome, duas rotinas gravando os mesmos dados). A trava some sozinha quando o processo termina,
mesmo que ele seja derrubado.
"""
import fcntl
from contextlib import contextmanager
from pathlib import Path

from django.conf import settings


@contextmanager
def trava(nome):
    """Entrega True se esta rodada ficou com a trava, False se outra já está rodando."""
    pasta = Path(settings.BASE_DIR) / "logs"
    pasta.mkdir(exist_ok=True)
    with open(pasta / f"{nome}.trava", "a") as arquivo:
        try:
            fcntl.flock(arquivo, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            livre = False
        else:
            livre = True
        yield livre
