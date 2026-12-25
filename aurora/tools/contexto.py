"""Utilitários compartilhados pelas tools.

Garantia 2: o apartamento usado pelas tools vem SEMPRE da sessão. A fonte
da verdade é a tabela ``sessoes`` (gravada uma única vez em
``POST /sessoes``), consultada pelo id da sessão em execução. Nenhuma tool
tem parâmetro de apartamento, então o modelo não tem como escolher outro.
"""

from typing import Any

from google.adk.tools import ToolContext

from aurora import repositorio as repo

ERRO_SESSAO = {
    "sucesso": False,
    "motivo": "sessao_sem_apartamento",
    "mensagem": "Não foi possível identificar o apartamento desta sessão.",
}


def apartamento_da_sessao(tool_context: ToolContext) -> str | None:
    """Apartamento dono da sessão em execução (ou None se não houver)."""
    apartamento = repo.apartamento_da_sessao(tool_context.session.id)
    # O state da sessão também guarda o apartamento; se divergir da tabela,
    # algo está errado e a tool não deve agir.
    if apartamento is None or tool_context.state.get("apartamento") != apartamento:
        return None
    return apartamento


def pedir_confirmacao(
    tool_context: ToolContext, acao: str, detalhes: dict[str, Any], hint: str
) -> dict[str, Any]:
    """Suspende a tool até o morador responder pela rota de confirmações.

    ``request_confirmation`` faz o ADK emitir um ``adk_request_confirmation``
    (long-running). A tool só é executada de novo quando a API devolver a
    resposta do morador como FunctionResponse; texto na conversa não conta.
    """
    tool_context.request_confirmation(
        hint=hint, payload={"acao": acao, "detalhes": detalhes}
    )
    # Encerra o turno aqui: o modelo não resume nem tenta outra coisa.
    tool_context.actions.skip_summarization = True
    return {
        "sucesso": False,
        "status": "aguardando_confirmacao_do_morador",
        "mensagem": "Ação pendente de confirmação do morador pelo aplicativo.",
    }
