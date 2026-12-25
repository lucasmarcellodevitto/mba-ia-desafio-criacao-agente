"""API HTTP do assistente do Residencial Aurora (contrato do desafio).

Rotas de conversa passam pelo assistente (aurora.servico). Rotas de
verificação leem os dados do condomínio direto, sem passar pelo modelo.
"""

from typing import Any

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from aurora import repositorio as repo
from aurora import servico
from aurora.servico import ConfirmacaoInvalida, SessaoNaoEncontrada

app = FastAPI(title="Residencial Aurora - Assistente virtual")


class CriarSessao(BaseModel):
    apartamento: str = Field(min_length=1)


class SessaoCriada(BaseModel):
    session_id: str


class Mensagem(BaseModel):
    texto: str = Field(min_length=1)


class RespostaConfirmacao(BaseModel):
    id: str
    confirmado: bool


class ConfirmacaoPendente(BaseModel):
    id: str
    acao: str
    detalhes: dict[str, Any]


class RespostaConversa(BaseModel):
    resposta: str
    confirmacoes_pendentes: list[ConfirmacaoPendente]


class Reserva(BaseModel):
    codigo: str
    area: str
    data: str


class Visitante(BaseModel):
    nome: str
    data: str


def _sessao_nao_encontrada() -> HTTPException:
    return HTTPException(status_code=404, detail="Sessão não encontrada.")


# ---------------------------------------------------------------------------
# Conversa
# ---------------------------------------------------------------------------


@app.post("/sessoes", status_code=201, response_model=SessaoCriada)
async def criar_sessao(corpo: CriarSessao) -> SessaoCriada:
    apartamento = corpo.apartamento.strip()
    if not repo.apartamento_existe(apartamento):
        raise HTTPException(status_code=422, detail="Apartamento inexistente.")
    session_id = await servico.criar_sessao(apartamento)
    return SessaoCriada(session_id=session_id)


@app.post("/sessoes/{session_id}/mensagens", response_model=RespostaConversa)
async def enviar_mensagem(session_id: str, corpo: Mensagem) -> dict[str, Any]:
    try:
        return await servico.enviar_mensagem(session_id, corpo.texto)
    except SessaoNaoEncontrada:
        raise _sessao_nao_encontrada() from None


@app.post("/sessoes/{session_id}/confirmacoes", response_model=RespostaConversa)
async def responder_confirmacao(session_id: str, corpo: RespostaConfirmacao) -> dict[str, Any]:
    try:
        return await servico.responder_confirmacao(session_id, corpo.id, corpo.confirmado)
    except SessaoNaoEncontrada:
        raise _sessao_nao_encontrada() from None
    except ConfirmacaoInvalida:
        raise HTTPException(
            status_code=409,
            detail="Não existe confirmação pendente com esse id nesta sessão.",
        ) from None


@app.get("/sessoes/{session_id}/eventos")
async def listar_eventos(session_id: str) -> list[dict[str, Any]]:
    try:
        return await servico.listar_eventos(session_id)
    except SessaoNaoEncontrada:
        raise _sessao_nao_encontrada() from None


# ---------------------------------------------------------------------------
# Verificação (leem os dados direto, sem o modelo)
# ---------------------------------------------------------------------------


@app.get("/apartamentos/{numero}/reservas", response_model=list[Reserva])
def reservas_do_apartamento(numero: str) -> list[dict[str, str]]:
    return repo.listar_reservas(numero)


@app.get("/apartamentos/{numero}/visitantes", response_model=list[Visitante])
def visitantes_do_apartamento(numero: str) -> list[dict[str, str]]:
    return repo.listar_visitantes(numero)
