"""Validates a customer's print PDF on local disk, before publishing it."""
import hashlib
import logging
import os
import re
import subprocess
import sys
from pathlib import Path
from threading import BoundedSemaphore

MAX_UPLOAD_BYTES = 500 * 1024 * 1024
MAX_FILES = 20
BLOCK_SIZE = 1024 * 1024
_MAX_OBJECTS = 500_000
_VALIDATORS = BoundedSemaphore(2)
logger = logging.getLogger(__name__)


class InvalidPrintPdf(ValueError):
    pass


class PrintPdfTooLarge(InvalidPrintPdf):
    pass


class PrintPdfValidationUnavailable(RuntimeError):
    pass


def pdf_filename(filename: str | None) -> str:
    name = filename or ""
    if (
        len(name) > 180
        or len(name) <= 4
        or not name.lower().endswith(".pdf")
        or re.search(r'[<>:"/\\|?*\x00-\x1f]', name)
        or re.fullmatch(r"(?i:CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|COM[0-9¹²³]|LPT[0-9¹²³])", name.split(".")[0].rstrip())
    ):
        raise InvalidPrintPdf("Envie somente arquivos .pdf com nome válido.")
    return name


def check_size(size: int, limit: int = MAX_UPLOAD_BYTES) -> None:
    if size <= 0:
        raise InvalidPrintPdf("O PDF está vazio.")
    if size > limit:
        raise PrintPdfTooLarge("O limite de envio é de 500 MiB por vez.")


def copy_local_pdf(source, destination: Path, limit: int) -> tuple[int, str]:
    size = 0
    digest = hashlib.sha256()
    with destination.open("xb") as output:
        for block in iter(lambda: source.read(BLOCK_SIZE), b""):
            size += len(block)
            check_size(size, limit)
            digest.update(block)
            output.write(block)
    check_size(size, limit)
    return size, digest.hexdigest()


def sha256_pdf(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(BLOCK_SIZE), b""):
            digest.update(block)
    return digest.hexdigest()


def validate_local_pdf(path: Path) -> None:
    with path.open("rb") as source:
        if not source.read(5).startswith(b"%PDF-"):
            raise InvalidPrintPdf("O conteúdo do arquivo não é um PDF.")
    if not _VALIDATORS.acquire(timeout=15):
        raise PrintPdfValidationUnavailable("A verificação de PDF está ocupada. Tente novamente.")
    try:
        scan = subprocess.run(
            [sys.executable, "-B", str(Path(__file__).resolve()), str(path)],
            capture_output=True,
            timeout=90,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except subprocess.TimeoutExpired as exc:
        raise InvalidPrintPdf("A análise do PDF excedeu o tempo permitido. Exporte o PDF novamente.") from exc
    except OSError as exc:
        raise PrintPdfValidationUnavailable("A verificação de PDF está indisponível.") from exc
    finally:
        _VALIDATORS.release()
    if scan.returncode == 2:
        raise InvalidPrintPdf(scan.stdout.decode("utf-8").strip())
    if scan.returncode:
        logger.error("O validador de PDF terminou com código %s", scan.returncode)
        raise PrintPdfValidationUnavailable("A verificação de PDF está indisponível.")


def _inspect_pdf(path: Path) -> None:
    import pikepdf

    blocked_keys = {
        "/AA", "/OpenAction", "/AcroForm", "/JS", "/JavaScript",
        "/EmbeddedFiles", "/EF", "/XFA", "/RichMediaContent", "/RichMediaSettings",
    }
    blocked_types = {
        "/EmbeddedFile", "/FileAttachment", "/RichMedia", "/Screen",
        "/Movie", "/Sound", "/3D", "/Launch", "/GoToR", "/GoToE",
        "/SubmitForm", "/ImportData", "/Rendition", "/SetOCGState", "/Hide", "/URI",
    }
    try:
        with pikepdf.Pdf.open(path, attempt_recovery=False) as pdf:
            if pdf.is_encrypted:
                raise InvalidPrintPdf("Envie um PDF sem proteção por senha ou criptografia.")
            if not pdf.pages:
                raise InvalidPrintPdf("O PDF precisa conter pelo menos uma página.")
            if len(pdf.objects) > _MAX_OBJECTS:
                raise InvalidPrintPdf("O PDF é complexo demais para a verificação de impressão.")
            for page in pdf.pages:
                if str(page.obj.get("/Type")) != "/Page":
                    raise InvalidPrintPdf("O PDF contém uma página inválida.")
                box = page.mediabox
                if len(box) != 4 or not (box[0] < box[2] and box[1] < box[3]):
                    raise InvalidPrintPdf("O PDF contém uma página sem área de impressão válida.")

            # Every indirect object is visited once. Direct objects can be nested
            # in arrays or dictionaries. Image and font streams stay compressed.
            remaining = _MAX_OBJECTS
            for root in pdf.objects:
                pending = [(root, True, 0)]
                while pending:
                    obj, is_root, depth = pending.pop()
                    if not isinstance(obj, (pikepdf.Dictionary, pikepdf.Stream, pikepdf.Array)):
                        continue
                    if obj.is_indirect and not is_root:
                        continue
                    remaining -= 1
                    if remaining < 0 or depth > 100:
                        raise InvalidPrintPdf("O PDF é complexo demais para a verificação de impressão.")
                    if isinstance(obj, pikepdf.Array):
                        pending.extend((item, False, depth + 1) for item in obj)
                        continue
                    external_stream = isinstance(obj, pikepdf.Stream) and "/F" in obj
                    if external_stream or blocked_keys.intersection(obj.keys()) or any(
                        isinstance(value, pikepdf.Name) and str(value) in blocked_types
                        for value in (obj.get("/S"), obj.get("/Type"), obj.get("/Subtype"))
                    ):
                        raise InvalidPrintPdf("O PDF contém conteúdo interativo ou anexos. Exporte como PDF de impressão.")
                    pending.extend((value, False, depth + 1) for _, value in obj.items())
            if pdf.get_warnings():
                raise InvalidPrintPdf("A estrutura do PDF está incorreta. Exporte o arquivo novamente.")
    except pikepdf.PasswordError as exc:
        raise InvalidPrintPdf("Envie um PDF sem proteção por senha ou criptografia.") from exc
    except (pikepdf.PdfError, ValueError, TypeError, IndexError, AttributeError, RuntimeError) as exc:
        if isinstance(exc, InvalidPrintPdf):
            raise
        raise InvalidPrintPdf("A estrutura do PDF está incorreta. Exporte o arquivo novamente.") from exc


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        _inspect_pdf(Path(sys.argv[1]))
    except InvalidPrintPdf as exc:
        print(exc)
        sys.exit(2)
