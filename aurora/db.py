"""Conexão e schema do banco SQLite do condomínio.

As regras críticas de integridade moram aqui, no próprio banco, e valem
no instante da gravação, independentemente de quem chama:

- ``ux_reservas_area_data_ativa``: índice UNIQUE parcial que impede duas
  reservas ATIVAS para a mesma área na mesma data (Garantia 5).
- ``reservas.codigo`` é PRIMARY KEY e reservas canceladas nunca são
  apagadas, só marcadas como ``cancelada``: um código nunca se repete.
- ``sessoes.apartamento`` é gravado uma única vez, na criação da sessão
  (Garantia 2).
- ``confirmacoes.status`` só sai de ``pendente`` uma vez (Garantia 1).
"""

import sqlite3
from contextlib import contextmanager
from typing import Iterator

from aurora.config import DB_CONDOMINIO, ESTADO_DIR

SCHEMA = """
CREATE TABLE IF NOT EXISTS reservas (
    codigo       TEXT PRIMARY KEY,
    apartamento  TEXT NOT NULL,
    area         TEXT NOT NULL,
    data         TEXT NOT NULL,
    status       TEXT NOT NULL DEFAULT 'ativa'
                 CHECK (status IN ('ativa', 'cancelada')),
    criada_em    TEXT NOT NULL DEFAULT (datetime('now')),
    cancelada_em TEXT
);

-- Garantia 5: exclusividade da reserva no instante da gravação.
CREATE UNIQUE INDEX IF NOT EXISTS ux_reservas_area_data_ativa
    ON reservas (area, data) WHERE status = 'ativa';

CREATE INDEX IF NOT EXISTS ix_reservas_apartamento
    ON reservas (apartamento);

CREATE TABLE IF NOT EXISTS visitantes (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    apartamento TEXT NOT NULL,
    nome        TEXT NOT NULL,
    data        TEXT NOT NULL,
    criada_em   TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS ix_visitantes_apartamento
    ON visitantes (apartamento);

-- Garantia 2: dono de cada sessão, definido uma única vez.
CREATE TABLE IF NOT EXISTS sessoes (
    session_id  TEXT PRIMARY KEY,
    apartamento TEXT NOT NULL,
    criada_em   TEXT NOT NULL DEFAULT (datetime('now'))
);

-- Garantia 1: confirmações pedidas pelas tools e respondidas pela API.
CREATE TABLE IF NOT EXISTS confirmacoes (
    id            TEXT PRIMARY KEY,
    session_id    TEXT NOT NULL,
    acao          TEXT NOT NULL,
    detalhes      TEXT NOT NULL,
    status        TEXT NOT NULL DEFAULT 'pendente'
                  CHECK (status IN ('pendente', 'aprovada', 'negada', 'expirada')),
    criada_em     TEXT NOT NULL DEFAULT (datetime('now')),
    respondida_em TEXT
);

CREATE INDEX IF NOT EXISTS ix_confirmacoes_sessao
    ON confirmacoes (session_id, status);
"""


def _abrir() -> sqlite3.Connection:
    ESTADO_DIR.mkdir(parents=True, exist_ok=True)
    # isolation_level=None: as transações são abertas explicitamente
    # (BEGIN IMMEDIATE) por quem grava.
    conn = sqlite3.connect(DB_CONDOMINIO, timeout=10, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=10000")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def inicializar() -> None:
    """Cria as tabelas e índices que ainda não existem (idempotente)."""
    with conexao() as conn:
        conn.executescript(SCHEMA)


@contextmanager
def conexao() -> Iterator[sqlite3.Connection]:
    """Conexão para leituras (autocommit)."""
    conn = _abrir()
    try:
        yield conn
    finally:
        conn.close()


@contextmanager
def transacao() -> Iterator[sqlite3.Connection]:
    """Transação de escrita com lock de escrita obtido já no início.

    ``BEGIN IMMEDIATE`` faz duas gravações concorrentes se enfileirarem
    (respeitando ``busy_timeout``) em vez de falharem com "database is locked".
    """
    conn = _abrir()
    try:
        conn.execute("BEGIN IMMEDIATE")
        try:
            yield conn
        except BaseException:
            conn.execute("ROLLBACK")
            raise
        else:
            conn.execute("COMMIT")
    finally:
        conn.close()
