"""
Biblioteca de fontes da Papelaria (``Modelos/papelaria/fontes``).

PDFs exportados do Corel trazem as fontes em subconjunto: só as letras usadas.
Ao editar um texto com letras que não estavam lá, a prova usa a fonte inteira
desta biblioteca (TTF/OTF enviados em Configurações → Papelaria → Fontes),
achada pelo nome da fonte no PDF.
"""

from __future__ import annotations

import re
import struct
from pathlib import Path
from typing import Any, Optional

EXTENSOES = (".ttf", ".otf")
TAMANHO_MAX = 20 * 1024 * 1024
_ASSINATURAS = (b"\x00\x01\x00\x00", b"OTTO", b"true")
_cache: dict[str, tuple[float, int, dict[str, Any]]] = {}


class FontesError(Exception):
    pass


def raiz() -> Path:
    from services.papelaria_prova_pdf_service import RAIZ_MODELOS_PDF

    return RAIZ_MODELOS_PDF.parent / "fontes"


def nome_postscript(buf: bytes) -> Optional[str]:
    """Nome PostScript (tabela «name», id 6) de um TTF/OTF — é o nome que o PDF usa."""
    try:
        if buf[:4] not in _ASSINATURAS:
            return None
        (n,) = struct.unpack(">H", buf[4:6])
        for i in range(n):
            tag, _soma, off, _ln = struct.unpack(">4sIII", buf[12 + 16 * i : 28 + 16 * i])
            if tag != b"name":
                continue
            _fmt, qtd, base = struct.unpack(">HHH", buf[off : off + 6])
            for j in range(qtd):
                plat, _enc, _ling, nid, ln, o = struct.unpack(">6H", buf[off + 6 + 12 * j : off + 18 + 12 * j])
                if nid != 6:
                    continue
                cru = buf[off + base + o : off + base + o + ln]
                nome = (cru.decode("utf-16-be") if plat in (0, 3) else cru.decode("latin-1")).strip()
                if nome:
                    return nome
    except (struct.error, UnicodeDecodeError):
        return None
    return None


def _ler(caminho: Path) -> dict[str, Any]:
    import fitz

    from services.papelaria_prova_pdf_service import _chave_fonte

    st = caminho.stat()
    guardado = _cache.get(str(caminho))
    if guardado and guardado[0] == st.st_mtime and guardado[1] == st.st_size:
        return guardado[2]
    buf = caminho.read_bytes()
    ps = nome_postscript(buf) or caminho.stem
    exibido = fitz.Font(fontbuffer=buf).name
    info = {
        "arquivo": caminho.name,
        "nome": ps,
        "nome_exibido": exibido,
        "tamanho_kb": round(st.st_size / 1024),
        "chaves": sorted({_chave_fonte(ps), _chave_fonte(exibido), _chave_fonte(caminho.stem)}),
    }
    _cache[str(caminho)] = (st.st_mtime, st.st_size, info)
    return info


def listar() -> list[dict[str, Any]]:
    pasta = raiz()
    if not pasta.is_dir():
        return []
    out = []
    for p in sorted(pasta.iterdir(), key=lambda p: p.name.lower()):
        if p.suffix.lower() in EXTENSOES and p.is_file():
            try:
                out.append(_ler(p))
            except Exception:  # noqa: BLE001 — arquivo estragado não derruba a lista
                continue
    return out


def buscar(nome_pdf: str) -> Optional[Path]:
    """Arquivo da biblioteca com a fonte de nome ``nome_pdf`` (como está no PDF)."""
    from services.papelaria_prova_pdf_service import _chave_fonte

    chave = _chave_fonte(nome_pdf)
    for info in listar():
        if chave in info["chaves"]:
            return raiz() / info["arquivo"]
    return None


def salvar(nome_arquivo: str, conteudo: bytes) -> dict[str, Any]:
    import fitz

    ext = Path(nome_arquivo or "").suffix.lower()
    if ext not in EXTENSOES:
        raise FontesError("Envie a fonte em TTF ou OTF.")
    if len(conteudo) > TAMANHO_MAX:
        raise FontesError("Fonte muito grande (máx. 20 MB).")
    ps = nome_postscript(conteudo)
    if not ps:
        raise FontesError("Arquivo de fonte inválido (só TTF/OTF; coleções .ttc não são aceitas).")
    try:
        fitz.Font(fontbuffer=conteudo)
    except Exception as exc:  # noqa: BLE001
        raise FontesError("Não consegui ler esta fonte.") from exc
    seguro = re.sub(r"[^A-Za-z0-9_.-]", "_", ps)[:80] + ext
    pasta = raiz()
    pasta.mkdir(parents=True, exist_ok=True)
    # Mesma fonte (mesmo nome PostScript) em outra extensão: substitui.
    for outro in pasta.glob(re.sub(r"[^A-Za-z0-9_.-]", "_", ps)[:80] + ".*"):
        if outro.suffix.lower() in EXTENSOES and outro.name != seguro:
            outro.unlink()
    destino = pasta / seguro
    tmp = destino.with_suffix(destino.suffix + ".tmp")
    tmp.write_bytes(conteudo)
    tmp.replace(destino)
    return _ler(destino)


def remover(arquivo: str) -> None:
    if not re.fullmatch(r"[A-Za-z0-9_.-]{1,90}", arquivo or "") or Path(arquivo).suffix.lower() not in EXTENSOES:
        raise FontesError("Fonte inválida.")
    caminho = raiz() / arquivo
    if not caminho.is_file():
        raise FontesError("Fonte não encontrada.")
    caminho.unlink()
    _cache.pop(str(caminho), None)
