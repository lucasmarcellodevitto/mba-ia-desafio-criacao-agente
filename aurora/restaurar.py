"""Comando de restauração: volta o condomínio ao estado de dados/.

Uso: ``uv run aurora-restaurar`` (com a API parada).

Apaga o estado mutável (reservas, visitantes, confirmações e sessões do
ADK) e recarrega reservas e visitantes a partir de dados/*.json. Os
arquivos de dados/ só são lidos, nunca alterados.
"""

import json

from aurora import db
from aurora.config import DADOS_DIR, DB_CONDOMINIO, DB_SESSOES, ESTADO_DIR


def _apagar_banco(caminho) -> None:
    for sufixo in ("", "-wal", "-shm", "-journal"):
        arquivo = caminho.with_name(caminho.name + sufixo)
        arquivo.unlink(missing_ok=True)


def restaurar() -> dict[str, int]:
    ESTADO_DIR.mkdir(parents=True, exist_ok=True)
    _apagar_banco(DB_CONDOMINIO)
    _apagar_banco(DB_SESSOES)  # Decisão D4: sessões também voltam a zero.

    db.inicializar()

    with open(DADOS_DIR / "reservas.json", encoding="utf-8") as f:
        reservas = json.load(f)
    with open(DADOS_DIR / "visitantes.json", encoding="utf-8") as f:
        visitantes = json.load(f)

    with db.transacao() as conn:
        conn.executemany(
            "INSERT INTO reservas (codigo, apartamento, area, data, status)"
            " VALUES (:codigo, :apartamento, :area, :data, 'ativa')",
            reservas,
        )
        conn.executemany(
            "INSERT INTO visitantes (apartamento, nome, data)"
            " VALUES (:apartamento, :nome, :data)",
            visitantes,
        )
    return {"reservas": len(reservas), "visitantes": len(visitantes)}


def main() -> None:
    totais = restaurar()
    print(
        "Dados restaurados a partir de dados/: "
        f"{totais['reservas']} reservas, {totais['visitantes']} visitantes. "
        "Sessões e confirmações apagadas."
    )


if __name__ == "__main__":
    main()
