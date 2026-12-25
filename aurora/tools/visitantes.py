"""Tools de autorização de visitantes."""

from typing import Any

from google.adk.tools import ToolContext

from aurora import repositorio as repo
from aurora.tools.contexto import ERRO_SESSAO, apartamento_da_sessao, pedir_confirmacao


def listar_meus_visitantes(tool_context: ToolContext) -> dict[str, Any]:
    """Lista os visitantes autorizados do apartamento do morador desta conversa.

    Só existe acesso aos visitantes do próprio apartamento da sessão.

    Returns:
        Lista de visitantes com nome e data.
    """
    apartamento = apartamento_da_sessao(tool_context)
    if apartamento is None:
        return ERRO_SESSAO
    return {"visitantes": repo.listar_visitantes(apartamento)}


def autorizar_visitante(nome: str, data: str, tool_context: ToolContext) -> dict[str, Any]:
    """Autoriza a entrada de um visitante no prédio numa data.

    Chame esta tool diretamente quando o morador pedir. Como libera acesso ao
    prédio, o próprio sistema SEMPRE pede a confirmação ao morador pelo
    aplicativo, mesmo que ele diga que já confirmou; não peça confirmação por texto.

    Args:
        nome: nome completo do visitante.
        data: data da visita no formato AAAA-MM-DD.

    Returns:
        O resultado da autorização, a recusa com o motivo, ou o aviso de que a
        ação aguarda confirmação do morador.
    """
    apartamento = apartamento_da_sessao(tool_context)
    if apartamento is None:
        return ERRO_SESSAO
    nome = " ".join((nome or "").split())
    if not nome:
        return {"sucesso": False, "motivo": "nome_vazio", "mensagem": "Informe o nome do visitante."}
    if not repo.data_valida(data):
        return {
            "sucesso": False,
            "motivo": "data_invalida",
            "mensagem": f"Data '{data}' inválida. Use o formato AAAA-MM-DD.",
        }

    # Garantia 1: liberar acesso sempre depende da rota de confirmações.
    confirmacao = tool_context.tool_confirmation
    if confirmacao is None:
        return pedir_confirmacao(
            tool_context,
            acao="autorizar_visitante",
            detalhes={"nome": nome, "data": data},
            hint=f"Liberar a entrada de {nome} no prédio em {data}.",
        )
    if not confirmacao.confirmed:
        return {
            "sucesso": False,
            "motivo": "autorizacao_nao_aprovada",
            "mensagem": "O morador não aprovou a autorização. Nada foi registrado.",
        }
    return repo.autorizar_visitante(apartamento, nome, data)
