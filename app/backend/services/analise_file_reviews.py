"""Resultados dos PDFs registrados na conclusão da análise de uma versão."""
import json
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints

from database import db


FileName = Annotated[
    str, StringConstraints(min_length=1, max_length=255, pattern=r"^[^/\\]+$")
]


class ReviewedFile(BaseModel):
    nome: FileName
    componente: Literal["Capa", "Miolo"]
    semProblemas: bool


class AnaliseFileReview(BaseModel):
    pasta: FileName
    arquivos: list[ReviewedFile] = Field(min_length=1, max_length=500)


def ensure_analise_file_reviews_schema() -> None:
    db.execute_query(
        """
        CREATE TABLE IF NOT EXISTS tabAnaliseArquivosRevisados (
            AnaliseId BIGINT NOT NULL,
            Pasta VARCHAR(255) COLLATE utf8mb4_bin NOT NULL,
            Arquivos LONGTEXT NOT NULL,
            PRIMARY KEY (AnaliseId, Pasta)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """
    )


def load_file_reviews(analise_id: int) -> list[dict]:
    rows = db.execute_query(
        "SELECT Pasta, Arquivos FROM tabAnaliseArquivosRevisados WHERE AnaliseId=%s",
        (analise_id,),
    )
    return [{"pasta": row["Pasta"], "arquivos": json.loads(row["Arquivos"])} for row in rows]


def save_file_review(cursor, analise_id: int, review: AnaliseFileReview) -> None:
    arquivos = json.dumps([file.model_dump() for file in review.arquivos], ensure_ascii=False)
    cursor.execute(
        """
        INSERT INTO tabAnaliseArquivosRevisados (AnaliseId, Pasta, Arquivos)
        VALUES (%s, %s, %s)
        ON DUPLICATE KEY UPDATE Arquivos=%s
        """,
        (analise_id, review.pasta.lower(), arquivos, arquivos),
    )
