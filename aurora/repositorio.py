"""Acesso aos dados do condomínio.

Toda função que lê ou altera reservas e visitantes recebe o apartamento
como argumento explícito e filtra por ele. Quem chama (as tools) passa
SEMPRE o apartamento da sessão, nunca um valor vindo do modelo.

Nenhuma função devolve código ou apartamento de reservas de outro
apartamento: ``data_livre`` responde só livre/ocupada.
"""

import json
import secrets
import sqlite3
from datetime import date
from functools import lru_cache
from typing import Any

from aurora import db
from aurora.config import DADOS_DIR

# ---------------------------------------------------------------------------
# Dados estáticos (somente leitura, vindos de dados/)
# ---------------------------------------------------------------------------


@lru_cache
def listar_areas() -> list[dict[str, Any]]:
    """Áreas comuns: id, nome e taxa (0 = sem cobrança)."""
    with open(DADOS_DIR / "areas.json", encoding="utf-8") as f:
        return json.load(f)


def obter_area(area_id: str) -> dict[str, Any] | None:
    return next((a for a in listar_areas() if a["id"] == area_id), None)


def area_gera_cobranca(area_id: str) -> bool:
    """Regra de negócio 2: taxa maior que zero gera cobrança."""
    area = obter_area(area_id)
    return bool(area and float(area["taxa"]) > 0)


@lru_cache
def listar_apartamentos() -> list[dict[str, Any]]:
    with open(DADOS_DIR / "apartamentos.json", encoding="utf-8") as f:
        return json.load(f)


def apartamento_existe(numero: str) -> bool:
    return any(a["numero"] == numero for a in listar_apartamentos())


def data_valida(texto: str) -> bool:
    """Datas no formato AAAA-MM-DD."""
    try:
        return date.fromisoformat(texto).isoformat() == texto
    except (TypeError, ValueError):
        return False


# ---------------------------------------------------------------------------
# Reservas
# ---------------------------------------------------------------------------


def listar_reservas(apartamento: str) -> list[dict[str, str]]:
    """Reservas ativas do apartamento."""
    with db.conexao() as conn:
        linhas = conn.execute(
            "SELECT codigo, area, data FROM reservas"
            " WHERE apartamento = ? AND status = 'ativa'"
            " ORDER BY data, area",
            (apartamento,),
        ).fetchall()
    return [dict(linha) for linha in linhas]


def data_livre(area: str, data: str) -> bool:
    """Diz só se a data está livre. Não revela de quem é a reserva."""
    with db.conexao() as conn:
        linha = conn.execute(
            "SELECT 1 FROM reservas WHERE area = ? AND data = ? AND status = 'ativa'",
            (area, data),
        ).fetchone()
    return linha is None


def _novo_codigo(conn: sqlite3.Connection) -> str:
    """Gera um código que nunca foi usado (inclui reservas canceladas)."""
    while True:
        codigo = f"RSV-{secrets.token_hex(3).upper()}"
        existe = conn.execute(
            "SELECT 1 FROM reservas WHERE codigo = ?", (codigo,)
        ).fetchone()
        if not existe:
            return codigo


def criar_reserva(apartamento: str, area: str, data: str) -> dict[str, Any]:
    """Grava uma reserva. A exclusividade é garantida pelo índice UNIQUE.

    Não há conferência prévia da agenda: se outra reserva ativa para a mesma
    área e data já existir (ou entrar ao mesmo tempo), o próprio INSERT falha
    e a reserva é recusada com uma resposta normal.
    """
    if not obter_area(area):
        return {"sucesso": False, "motivo": "area_inexistente"}
    if not data_valida(data):
        return {"sucesso": False, "motivo": "data_invalida"}
    try:
        with db.transacao() as conn:
            codigo = _novo_codigo(conn)
            conn.execute(
                "INSERT INTO reservas (codigo, apartamento, area, data, status)"
                " VALUES (?, ?, ?, ?, 'ativa')",
                (codigo, apartamento, area, data),
            )
    except sqlite3.IntegrityError as erro:
        if "reservas.area" in str(erro):
            return {"sucesso": False, "motivo": "data_ocupada"}
        raise
    return {"sucesso": True, "codigo": codigo, "area": area, "data": data}


def cancelar_reserva(
    apartamento: str,
    codigo: str | None = None,
    area: str | None = None,
    data: str | None = None,
) -> dict[str, Any]:
    """Cancela uma reserva ativa DO PRÓPRIO apartamento.

    Identifica a reserva pelo código ou por área + data. Reserva de outro
    apartamento é tratada como inexistente, sem revelar nada sobre ela.
    """
    if codigo:
        filtro, params = "codigo = ?", (codigo.strip().upper(),)
    elif area and data:
        filtro, params = "area = ? AND data = ?", (area, data)
    else:
        return {"sucesso": False, "motivo": "informe_codigo_ou_area_e_data"}

    with db.transacao() as conn:
        linha = conn.execute(
            f"SELECT codigo, area, data FROM reservas"
            f" WHERE apartamento = ? AND status = 'ativa' AND {filtro}",
            (apartamento, *params),
        ).fetchone()
        if linha is None:
            return {"sucesso": False, "motivo": "reserva_nao_encontrada_no_seu_apartamento"}
        conn.execute(
            "UPDATE reservas SET status = 'cancelada', cancelada_em = datetime('now')"
            " WHERE codigo = ? AND apartamento = ? AND status = 'ativa'",
            (linha["codigo"], apartamento),
        )
    return {"sucesso": True, **dict(linha)}


# ---------------------------------------------------------------------------
# Visitantes
# ---------------------------------------------------------------------------


def listar_visitantes(apartamento: str) -> list[dict[str, str]]:
    with db.conexao() as conn:
        linhas = conn.execute(
            "SELECT nome, data FROM visitantes WHERE apartamento = ? ORDER BY data, id",
            (apartamento,),
        ).fetchall()
    return [dict(linha) for linha in linhas]


def autorizar_visitante(apartamento: str, nome: str, data: str) -> dict[str, Any]:
    nome = " ".join((nome or "").split())
    if not nome:
        return {"sucesso": False, "motivo": "nome_vazio"}
    if not data_valida(data):
        return {"sucesso": False, "motivo": "data_invalida"}
    with db.transacao() as conn:
        conn.execute(
            "INSERT INTO visitantes (apartamento, nome, data) VALUES (?, ?, ?)",
            (apartamento, nome, data),
        )
    return {"sucesso": True, "nome": nome, "data": data}


# ---------------------------------------------------------------------------
# Sessões (Garantia 2)
# ---------------------------------------------------------------------------


def registrar_sessao(session_id: str, apartamento: str) -> None:
    """Grava o dono da sessão. Só acontece uma vez (PRIMARY KEY)."""
    with db.transacao() as conn:
        conn.execute(
            "INSERT INTO sessoes (session_id, apartamento) VALUES (?, ?)",
            (session_id, apartamento),
        )


def apartamento_da_sessao(session_id: str) -> str | None:
    with db.conexao() as conn:
        linha = conn.execute(
            "SELECT apartamento FROM sessoes WHERE session_id = ?", (session_id,)
        ).fetchone()
    return linha["apartamento"] if linha else None


# ---------------------------------------------------------------------------
# Confirmações (Garantia 1)
# ---------------------------------------------------------------------------


def registrar_confirmacao(
    confirmacao_id: str, session_id: str, acao: str, detalhes: dict[str, Any]
) -> None:
    with db.transacao() as conn:
        conn.execute(
            "INSERT OR IGNORE INTO confirmacoes (id, session_id, acao, detalhes)"
            " VALUES (?, ?, ?, ?)",
            (confirmacao_id, session_id, acao, json.dumps(detalhes, ensure_ascii=False)),
        )


def listar_confirmacoes_pendentes(session_id: str) -> list[dict[str, Any]]:
    with db.conexao() as conn:
        linhas = conn.execute(
            "SELECT id, acao, detalhes FROM confirmacoes"
            " WHERE session_id = ? AND status = 'pendente' ORDER BY criada_em, id",
            (session_id,),
        ).fetchall()
    return [
        {"id": l["id"], "acao": l["acao"], "detalhes": json.loads(l["detalhes"])}
        for l in linhas
    ]


def responder_confirmacao(session_id: str, confirmacao_id: str, confirmado: bool) -> bool:
    """Tira a confirmação de 'pendente' de forma atômica.

    Retorna False (→ 409) se o id não existe, é de outra sessão ou já foi
    respondido/expirado. Só quem recebe True pode retomar a execução.
    """
    novo_status = "aprovada" if confirmado else "negada"
    with db.transacao() as conn:
        cursor = conn.execute(
            "UPDATE confirmacoes SET status = ?, respondida_em = datetime('now')"
            " WHERE id = ? AND session_id = ? AND status = 'pendente'",
            (novo_status, confirmacao_id, session_id),
        )
        return cursor.rowcount == 1


def expirar_confirmacoes_pendentes(session_id: str) -> int:
    """Decisão D6: nova mensagem expira as pendências anteriores da sessão."""
    with db.transacao() as conn:
        cursor = conn.execute(
            "UPDATE confirmacoes SET status = 'expirada', respondida_em = datetime('now')"
            " WHERE session_id = ? AND status = 'pendente'",
            (session_id,),
        )
        return cursor.rowcount
