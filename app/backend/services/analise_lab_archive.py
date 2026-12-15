"""Armazenamento local dos derivados da Análise Lab."""
from __future__ import annotations

import os
import shutil
import stat
from dataclasses import dataclass
from pathlib import Path, PureWindowsPath

_ROOTS = {"development": r"D:\Archive\AnaliseLab", "production": r"S:\Archive\AnaliseLab"}
_REPARSE_POINT = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)


def _within(root: Path, *parts: str) -> Path:
    path = root
    for part in parts:
        win = PureWindowsPath(part)
        if not part or part.endswith((".", " ")) or win.name != part or ":" in part or "/" in part:
            raise ValueError("Nome de artefato inválido.")
        path = path / part
        try:
            info = path.lstat()
        except FileNotFoundError:
            continue
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & _REPARSE_POINT:
            raise OSError("O armazenamento da Análise Lab contém um link ou uma junção.")
    return path


def archive_root(environment: str) -> Path:
    """Valida o volume antes de tocar em qualquer pasta."""
    if environment not in _ROOTS or os.name != "nt":
        raise OSError("Volume local da Análise Lab indisponível neste ambiente.")
    from ctypes import windll

    root = Path(_ROOTS[environment])
    if windll.kernel32.GetDriveTypeW(root.anchor) != 3:  # DRIVE_FIXED
        raise OSError("A Análise Lab requer um disco fixo local.")
    return _within(Path(root.anchor), *root.parts[1:])


def os_path(root: Path, ano: int, os_id: int, *parts: str) -> Path:
    if not 1900 <= ano <= 9999 or not 0 < os_id <= 2_147_483_647:
        raise ValueError("Identificador de OS inválido.")
    return _within(root, str(ano), str(os_id), *parts)


@dataclass(frozen=True)
class Capacity:
    total: int
    free: int

    def level(self, reserve: int, required: int = 0) -> int:
        if self.free < reserve + required:
            return 3
        used = self.total - self.free
        if used * 100 >= self.total * 90:
            return 2
        if used * 100 >= self.total * 80:
            return 1
        return 0

    def recovered(self, reserve: int) -> bool:
        return self.free >= reserve and self.free * 100 > self.total * 25


def capacity(root: Path) -> Capacity:
    disk = shutil.disk_usage(root.anchor or root)
    if disk.total <= 0:
        raise OSError("Não foi possível medir a capacidade do volume da Análise Lab.")
    return Capacity(disk.total, disk.free)


def capacity_transition(sample: Capacity, reserve: int, previous: int, normal_count: int) -> tuple[int, int, bool]:
    observed = sample.level(reserve)
    if observed > previous:
        return observed, 0, True
    if previous and sample.recovered(reserve):
        if normal_count >= 1:
            return 0, 0, True
        return previous, normal_count + 1, False
    return previous, 0, False
