"""Lê as tintas originais dos elementos que a prova precisa redesenhar."""
from __future__ import annotations

from typing import Any

from pymupdf import mupdf

from services.papelaria_pdf_preto_k import k_de_cmyk, k_de_rgb

PRETO_K = "0 0 0 1 k"


def operador_cor(valores: tuple[float, ...], *, traco: bool = False) -> str:
    """Emite preto/cinza (gray, RGB ou CMYK neutro) só em K e conserva as cores cromáticas."""
    if len(valores) == 1:
        valores = (0, 0, 0, 1 - valores[0])
    elif (k := k_de_rgb(*valores) if len(valores) == 3 else k_de_cmyk(*valores) if len(valores) == 4 else None) is not None:
        valores = (0, 0, 0, k)
    operador = ("K" if traco else "k") if len(valores) == 4 else ("RG" if traco else "rg")
    partes = [f"{max(0., min(1., v)):.6f}".rstrip("0").rstrip(".") for v in valores]
    return " ".join(partes) + " " + operador


def normalizar_cor_texto(cor: str) -> str:
    """Converte cinza/RGB diretos. Preserva CMYK e cores nomeadas."""
    *componentes, operador = cor.split()
    if operador in ("g", "rg"):
        return operador_cor(tuple(float(v) for v in componentes))
    if operador in ("sc", "scn") and (
        (len(componentes) == 3 and componentes[:2] == ["/DeviceGray", "cs"])
        or (len(componentes) == 5 and componentes[:2] == ["/DeviceRGB", "cs"])
    ):
        return operador_cor(tuple(float(v) for v in componentes[2:]))
    return cor


def _operador_nativo(espaco: Any, cor: Any, *, traco: bool = False) -> str | None:
    if espaco is None:
        return None
    rgb = mupdf.ll_fz_colorspace_is_rgb(espaco) and mupdf.ll_fz_colorspace_is_device(espaco)
    if not (
        mupdf.ll_fz_colorspace_is_gray(espaco)
        or mupdf.ll_fz_colorspace_is_cmyk(espaco)
        or rgb
    ):
        return None
    n = mupdf.ll_fz_colorspace_n(espaco)
    valores = tuple(mupdf.floats_getitem(cor, i) for i in range(n))
    # ICC CMYK pode ter outro perfil para tintas coloridas. O cinza somente K
    # mantém os valores de separação mesmo quando o PDF declara /DefaultCMYK.
    if n == 4 and not mupdf.ll_fz_colorspace_is_device_cmyk(espaco) and any(valores[:3]):
        return None
    return operador_cor(valores, traco=traco)


def _coordenadas(rect: Any) -> tuple[float, float, float, float]:
    return rect.x0, rect.y0, rect.x1, rect.y1


class CoresPagina(mupdf.FzDevice2):
    """Dispositivo de leitura. get_texttrace/get_drawings expõem cores já convertidas."""

    def __init__(self, page: Any, *, incluir_fios: bool = False):
        super().__init__()
        self.textos: list[tuple[tuple[float, ...], str | None]] = []
        self._fios: dict[tuple[bool, tuple[float, ...]], str] = {}
        self.use_virtual_fill_text()
        self.use_virtual_stroke_text()
        if incluir_fios:
            self.use_virtual_fill_path()
            self.use_virtual_stroke_path()
        matriz = mupdf.FzMatrix(*tuple(page.derotation_matrix))
        pagina = page.this
        if isinstance(pagina, mupdf.PdfPage):
            pagina = mupdf.FzPage(pagina)
        mupdf.fz_run_page_contents(pagina, self, matriz, mupdf.FzCookie())
        mupdf.fz_close_device(self)

    def fill_text(self, ctx, text, ctm, colorspace, color, alpha, color_params):
        if alpha:
            rect = mupdf.ll_fz_bound_text(text, None, ctm)
            self.textos.append((_coordenadas(rect), _operador_nativo(colorspace, color)))

    def stroke_text(self, ctx, text, stroke, ctm, colorspace, color, alpha, color_params):
        self.fill_text(ctx, text, ctm, colorspace, color, alpha, color_params)

    def fill_path(self, ctx, path, even_odd, ctm, colorspace, color, alpha, color_params):
        if alpha:
            self._salvar_fio(path, ctm, colorspace, color, traco=False)

    def stroke_path(self, ctx, path, stroke, ctm, colorspace, color, alpha, color_params):
        if alpha:
            self._salvar_fio(path, ctm, colorspace, color, traco=True)

    def _salvar_fio(self, path, ctm, espaco, cor, *, traco: bool) -> None:
        rect = mupdf.ll_fz_bound_path(path, None, ctm)
        if rect.x1 - rect.x0 < 20 or rect.y1 - rect.y0 > 2:
            return
        if op := _operador_nativo(espaco, cor, traco=traco):
            chave = traco, tuple(round(v, 3) for v in _coordenadas(rect))
            self._fios[chave] = op

    def cor_fio(self, rect: Any, rgb: tuple[float, ...] | None, *, traco: bool) -> str:
        chave = traco, tuple(round(v, 3) for v in rect)
        return self._fios.get(chave) or operador_cor(rgb or (0,), traco=traco)
