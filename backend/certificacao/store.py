"""Cursos e layouts da certificação, guardados em certificacao/dados/cursos.json (os PDFs em dados/layouts/)."""
import json
import os
import re
import threading
import uuid
from pathlib import Path

from .declaracao import analisar_modelo, limpar_modelo, validar_texto
from .gerador import DADOS_DIR, LAYOUTS_DIR, normalizar_layout

ARQ = DADOS_DIR / "cursos.json"
_lock = threading.RLock()

TIPOS = {"padrao": "Padrão", "incendio": "Incêndio (com local)", "coletivo": "Coletivo (instituição)"}
SUFIXOS_LAYOUT = (".pdf", ".png", ".jpg", ".jpeg")


def carregar() -> dict:
    with _lock:
        if not ARQ.exists():
            return {}
        cursos = json.loads(ARQ.read_text(encoding="utf-8"))
    for curso in cursos.values():
        _migrar_declaracoes(curso)
    return cursos


def _migrar_declaracoes(curso: dict) -> None:
    """Antes cada curso tinha um único "declaracao"; agora tem uma lista "declaracoes" (um modelo por assinatura)."""
    antigo = curso.pop("declaracao", None)
    curso.setdefault("declaracoes", [])
    if antigo and not curso["declaracoes"]:
        curso["declaracoes"].append({"id": "d1", "nome": "Padrão", **antigo})


def salvar(cursos: dict) -> None:
    with _lock:
        DADOS_DIR.mkdir(exist_ok=True)
        tmp = ARQ.with_suffix(".tmp")
        tmp.write_text(json.dumps(cursos, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, ARQ)  # troca atômica: uma queda no meio da gravação não corrompe o arquivo


def slug(texto: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", texto.lower()).strip("-")[:30] or "curso"


def _tipo_valido(tipo: str) -> str:
    if tipo not in TIPOS:
        raise ValueError("Tipo de curso inválido.")
    return tipo


def criar_curso(titulo: str, tipo: str) -> str:
    with _lock:
        cursos = carregar()
        chave = slug(titulo)
        while chave in cursos:
            chave += "-" + uuid.uuid4().hex[:3]
        cursos[chave] = {"titulo": titulo, "tipo": _tipo_valido(tipo), "layouts": []}
        salvar(cursos)
        return chave


def editar_curso(chave: str, titulo: str, tipo: str) -> None:
    with _lock:
        cursos = carregar()
        if chave not in cursos:
            raise KeyError(chave)
        cursos[chave].update({"titulo": titulo, "tipo": _tipo_valido(tipo)})
        salvar(cursos)


def excluir_curso(chave: str) -> None:
    with _lock:
        cursos = carregar()
        curso = cursos.pop(chave, {})
        for lay in curso.get("layouts", []):
            (LAYOUTS_DIR / lay["arquivo"]).unlink(missing_ok=True)
        for decl in curso.get("declaracoes", []):
            (LAYOUTS_DIR / decl["arquivo"]).unlink(missing_ok=True)
        salvar(cursos)


def adicionar_layout(chave: str, nome: str, upload) -> None:
    """upload: arquivo enviado (pdf/png/jpg); imagem vira PDF de 1 página."""
    sufixo = Path(upload.name).suffix.lower()
    if sufixo not in SUFIXOS_LAYOUT:
        raise ValueError("Envie PDF, PNG ou JPG.")
    with _lock:
        cursos = carregar()
        if chave not in cursos:
            raise KeyError(chave)
        lid = uuid.uuid4().hex[:6]
        LAYOUTS_DIR.mkdir(parents=True, exist_ok=True)
        tmp = LAYOUTS_DIR / f"_tmp{lid}{sufixo}"
        with tmp.open("wb") as f:
            for parte in upload.chunks():
                f.write(parte)
        destino = LAYOUTS_DIR / f"{chave}-{lid}.pdf"
        try:
            normalizar_layout(tmp, destino)
        except Exception as e:
            destino.unlink(missing_ok=True)
            raise ValueError("Não foi possível ler o arquivo do layout.") from e
        finally:
            tmp.unlink(missing_ok=True)
        cursos[chave]["layouts"].append({"id": lid, "nome": nome, "arquivo": destino.name})
        salvar(cursos)


def salvar_declaracao(chave: str, did: str | None, nome: str, texto: str, nome_curso: str, artigo: str, upload=None) -> dict:
    """
    Cria (did vazio) ou altera um modelo de declaração do curso: nome (ex.: quem assina), texto, nome do curso na
    declaração, artigo da instituição ("o"/"a") e o PDF do modelo (obrigatório ao criar). O PDF pode ter tudo na 1ª página
    ou as assinaturas em outra página (os dois formatos estão em declaracao._estrutura). Devolve o modelo gravado.
    """
    if artigo not in ("o", "a"):
        raise ValueError("Artigo da instituição: escolha “o” ou “a”.")
    validar_texto(texto)
    with _lock:
        cursos = carregar()
        if chave not in cursos:
            raise KeyError(chave)
        lista = cursos[chave]["declaracoes"]
        atual = next((d for d in lista if d["id"] == did), None) if did else None
        if did and not atual:
            raise KeyError(did)
        if not atual and upload is None:
            raise ValueError("Envie o PDF do modelo da declaração.")
        novo = {"id": atual["id"] if atual else uuid.uuid4().hex[:6], "nome": nome.strip() or "Modelo",
                "arquivo": atual["arquivo"] if atual else None,
                "texto": texto.strip(), "nome_curso": nome_curso.strip(), "artigo": artigo}
        if upload is not None:
            if Path(upload.name).suffix.lower() != ".pdf":
                raise ValueError("O modelo da declaração precisa ser um PDF.")
            LAYOUTS_DIR.mkdir(parents=True, exist_ok=True)
            destino = LAYOUTS_DIR / f"declaracao-{chave}-{novo['id']}-{uuid.uuid4().hex[:4]}.pdf"
            tmp = LAYOUTS_DIR / f"_tmp{uuid.uuid4().hex[:6]}.pdf"
            with tmp.open("wb") as f:
                for parte in upload.chunks():
                    f.write(parte)
            try:
                analisar_modelo(tmp)
                limpar_modelo(tmp, destino)
            except Exception as e:
                destino.unlink(missing_ok=True)
                raise ValueError(str(e) if isinstance(e, ValueError) else "Não foi possível ler o PDF do modelo.") from e
            finally:
                tmp.unlink(missing_ok=True)
            if atual:
                (LAYOUTS_DIR / atual["arquivo"]).unlink(missing_ok=True)
            novo["arquivo"] = destino.name
        if atual:
            lista[lista.index(atual)] = novo
        else:
            lista.append(novo)
        salvar(cursos)
        return novo


def excluir_declaracao(chave: str, did: str) -> None:
    with _lock:
        cursos = carregar()
        if chave not in cursos:
            raise KeyError(chave)
        lista = cursos[chave]["declaracoes"]
        antigo = next((d for d in lista if d["id"] == did), None)
        if not antigo:
            raise KeyError(did)
        lista.remove(antigo)
        (LAYOUTS_DIR / antigo["arquivo"]).unlink(missing_ok=True)
        salvar(cursos)


def excluir_layout(chave: str, lid: str) -> None:
    with _lock:
        cursos = carregar()
        if chave not in cursos:
            raise KeyError(chave)
        resto = []
        for lay in cursos[chave]["layouts"]:
            if lay["id"] == lid:
                (LAYOUTS_DIR / lay["arquivo"]).unlink(missing_ok=True)
            else:
                resto.append(lay)
        cursos[chave]["layouts"] = resto
        salvar(cursos)
