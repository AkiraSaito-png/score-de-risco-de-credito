"""Exporta as tabelas do PostgreSQL (home_credit) para arquivos Parquet em data/parquet.

A leitura é feita em blocos com cursor no servidor, então a memória usada não
depende do tamanho da tabela (bureau_balance tem ~27 milhões de linhas).

Uso:
    uv run python -m score_de_risco_de_credito.exportar_parquet
    uv run python -m score_de_risco_de_credito.exportar_parquet bureau bureau_balance
"""

import sys
import time
from pathlib import Path

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
from sqlalchemy import create_engine, text

DSN = "postgresql+psycopg:///home_credit"
PASTA = Path(__file__).resolve().parents[2] / "data" / "parquet"
BLOCO = 500_000
TABELAS = [
    "application_train",
    "application_test",
    "bureau",
    "bureau_balance",
    "credit_card_balance",
    "installments_payments",
    "pos_cash_balance",
    "previous_application",
]
# tipos do Postgres -> tipos do Arrow
TIPOS = {
    "bigint": pa.int64(),
    "integer": pa.int32(),
    "smallint": pa.int16(),
    "double precision": pa.float64(),
    "real": pa.float32(),
    "numeric": pa.float64(),
    "boolean": pa.bool_(),
    "text": pa.string(),
    "character varying": pa.string(),
}


def schema_da_tabela(tabela: str, conn) -> pa.Schema:
    """Schema fixo vindo do banco, para todos os blocos terem os mesmos tipos."""
    linhas = conn.execute(
        text(
            "SELECT column_name, data_type FROM information_schema.columns "
            "WHERE table_name = :t ORDER BY ordinal_position"
        ),
        {"t": tabela},
    ).all()
    return pa.schema([(nome, TIPOS[tipo]) for nome, tipo in linhas])


def exportar(tabela: str, engine) -> None:
    inicio = time.perf_counter()
    destino = PASTA / f"{tabela}.parquet"
    n = 0
    with engine.connect().execution_options(stream_results=True) as conn:
        schema = schema_da_tabela(tabela, conn)
        with pq.ParquetWriter(destino, schema, compression="zstd") as escritor:
            for bloco in pd.read_sql(text(f"SELECT * FROM {tabela}"), conn, chunksize=BLOCO):
                escritor.write_table(pa.Table.from_pandas(bloco, schema=schema, preserve_index=False))
                n += len(bloco)
    mb = destino.stat().st_size / 2**20
    print(f"{tabela}: {n:,} linhas, {mb:.1f} MB, {time.perf_counter() - inicio:.1f}s", flush=True)


def main() -> None:
    PASTA.mkdir(parents=True, exist_ok=True)
    engine = create_engine(DSN)
    for tabela in sys.argv[1:] or TABELAS:
        exportar(tabela, engine)


if __name__ == "__main__":
    main()
