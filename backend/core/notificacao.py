"""
Aviso na tela do Windows ao fim das sincronizações longas.

Usa o msg.exe, que abre uma janela que fica aberta até alguém fechar - quem deixou a
carga rodando à noite vê o resultado de manhã. Rodando no WSL, o Windows é acessado
por /mnt/c. Se não houver Windows (ex.: servidor Linux), o aviso é só ignorado.
"""
import shutil
import subprocess
from pathlib import Path

CAMINHOS_MSG = ("/mnt/c/Windows/System32/msg.exe", "C:/Windows/System32/msg.exe")


def notificar(titulo, texto):
    executavel = shutil.which("msg.exe") or next((c for c in CAMINHOS_MSG if Path(c).exists()), None)
    if not executavel:
        return False
    try:
        subprocess.run([executavel, "*", f"{titulo}\n\n{texto}"[:1000]], timeout=30, check=False,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        return False
    return True
