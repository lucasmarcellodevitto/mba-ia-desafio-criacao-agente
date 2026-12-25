"""Orquestração do Runner do ADK: sessões, mensagens e confirmações.

- Sessões persistidas em SQLite com ``DatabaseSessionService`` (Garantia 3).
- O apartamento é gravado uma única vez, na criação da sessão (Garantia 2).
- Confirmações: cada ``adk_request_confirmation`` emitido por uma tool vira
  uma linha ``pendente`` na tabela ``confirmacoes``. Só ``responder_confirmacao``
  devolve a resposta ao ADK, e só depois de tirar a pendência de ``pendente``
  de forma atômica; qualquer outro id gera ``ConfirmacaoInvalida`` (409)
  sem executar nada (Garantia 1).
"""

import asyncio
import logging
from collections import defaultdict
from typing import Any

from google.adk.apps import App
from google.adk.events import Event
from google.adk.runners import Runner
from google.adk.sessions import DatabaseSessionService, Session
from google.genai import types

from aurora import db
from aurora import repositorio as repo
from aurora.agentes import root_agent
from aurora.config import APP_NOME, DB_SESSOES, ESTADO_DIR

logger = logging.getLogger("aurora")

NOME_CONFIRMACAO = "adk_request_confirmation"
MENSAGEM_FALHA = "Desculpe, não consegui concluir agora. Tente novamente em instantes."


class SessaoNaoEncontrada(Exception):
    pass


class ConfirmacaoInvalida(Exception):
    pass


ESTADO_DIR.mkdir(parents=True, exist_ok=True)
db.inicializar()

session_service = DatabaseSessionService(
    db_url=f"sqlite+aiosqlite:///{DB_SESSOES}",
    connect_args={"timeout": 30},
)
app = App(name=APP_NOME, root_agent=root_agent)
runner = Runner(app=app, session_service=session_service)

# Uma execução por sessão de cada vez (sessões diferentes rodam em paralelo).
_locks: defaultdict[str, asyncio.Lock] = defaultdict(asyncio.Lock)


def _user_id(apartamento: str) -> str:
    return f"apartamento-{apartamento}"


async def criar_sessao(apartamento: str) -> str:
    sessao = await session_service.create_session(
        app_name=APP_NOME,
        user_id=_user_id(apartamento),
        state={"apartamento": apartamento},
    )
    repo.registrar_sessao(sessao.id, apartamento)
    return sessao.id


async def _carregar_sessao(session_id: str) -> tuple[str, Session]:
    apartamento = repo.apartamento_da_sessao(session_id)
    if apartamento is None:
        raise SessaoNaoEncontrada(session_id)
    sessao = await session_service.get_session(
        app_name=APP_NOME, user_id=_user_id(apartamento), session_id=session_id
    )
    if sessao is None:
        raise SessaoNaoEncontrada(session_id)
    return apartamento, sessao


def _registrar_pedido_de_confirmacao(session_id: str, evento: Event) -> None:
    for chamada in evento.get_function_calls():
        if chamada.name != NOME_CONFIRMACAO or not chamada.id:
            continue
        args = chamada.args or {}
        payload = (args.get("toolConfirmation") or {}).get("payload") or {}
        original = args.get("originalFunctionCall") or {}
        repo.registrar_confirmacao(
            chamada.id,
            session_id,
            acao=payload.get("acao") or original.get("name") or "acao",
            detalhes=payload.get("detalhes") or original.get("args") or {},
        )


async def _executar(session_id: str, apartamento: str, mensagem: types.Content) -> str:
    textos: list[str] = []
    try:
        async for evento in runner.run_async(
            user_id=_user_id(apartamento), session_id=session_id, new_message=mensagem
        ):
            _registrar_pedido_de_confirmacao(session_id, evento)
            if evento.author == "user" or evento.partial or not evento.content:
                continue
            for parte in evento.content.parts or []:
                if parte.text and not parte.thought:
                    textos.append(parte.text.strip())
    except Exception:  # noqa: BLE001 - a API responde normalmente mesmo se o modelo falhar
        logger.exception("Falha ao executar o agente na sessão %s", session_id)
        textos.append(MENSAGEM_FALHA)
    return "\n\n".join(t for t in textos if t)


def _resultado(session_id: str, resposta: str) -> dict[str, Any]:
    return {
        "resposta": resposta,
        "confirmacoes_pendentes": repo.listar_confirmacoes_pendentes(session_id),
    }


async def enviar_mensagem(session_id: str, texto: str) -> dict[str, Any]:
    async with _locks[session_id]:
        apartamento, _ = await _carregar_sessao(session_id)
        # Decisão D6: uma nova mensagem encerra as pendências anteriores, que
        # deixam de poder ser aprovadas (responder depois → 409).
        repo.expirar_confirmacoes_pendentes(session_id)
        mensagem = types.Content(role="user", parts=[types.Part(text=texto)])
        resposta = await _executar(session_id, apartamento, mensagem)
        return _resultado(session_id, resposta)


async def responder_confirmacao(session_id: str, confirmacao_id: str, confirmado: bool) -> dict[str, Any]:
    async with _locks[session_id]:
        apartamento, _ = await _carregar_sessao(session_id)
        # Atômico: só uma resposta tira a confirmação de 'pendente'.
        if not repo.responder_confirmacao(session_id, confirmacao_id, confirmado):
            raise ConfirmacaoInvalida(confirmacao_id)
        # Devolve a resposta ao ADK no formato que ele espera; o Runner a
        # encaminha ao agente autor do adk_request_confirmation, que reexecuta
        # a tool com tool_context.tool_confirmation preenchido.
        mensagem = types.Content(
            role="user",
            parts=[
                types.Part(
                    function_response=types.FunctionResponse(
                        id=confirmacao_id,
                        name=NOME_CONFIRMACAO,
                        response={"confirmed": confirmado},
                    )
                )
            ],
        )
        resposta = await _executar(session_id, apartamento, mensagem)
        return _resultado(session_id, resposta)


async def listar_eventos(session_id: str) -> list[dict[str, Any]]:
    _, sessao = await _carregar_sessao(session_id)
    return [
        evento.model_dump(mode="json", exclude_none=True, by_alias=True)
        for evento in sessao.events
    ]
