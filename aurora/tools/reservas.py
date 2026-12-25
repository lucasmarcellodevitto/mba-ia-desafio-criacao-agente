"""Tools de reservas das áreas comuns."""

from typing import Any

from google.adk.tools import ToolContext

from aurora import repositorio as repo
from aurora.tools.contexto import ERRO_SESSAO, apartamento_da_sessao, pedir_confirmacao


def _erro_area(area: str) -> dict[str, Any]:
    ids = ", ".join(a["id"] for a in repo.listar_areas())
    return {
        "sucesso": False,
        "motivo": "area_inexistente",
        "mensagem": f"Área '{area}' não existe. Use um destes ids: {ids}.",
    }


def _erro_data(data: str) -> dict[str, Any]:
    return {
        "sucesso": False,
        "motivo": "data_invalida",
        "mensagem": f"Data '{data}' inválida. Use o formato AAAA-MM-DD.",
    }


def listar_areas() -> dict[str, Any]:
    """Lista as áreas comuns que podem ser reservadas.

    Returns:
        Para cada área: id (usar nas outras tools), nome, taxa em reais e se a
        reserva gera cobrança (taxa maior que zero).
    """
    return {
        "areas": [
            {
                "id": a["id"],
                "nome": a["nome"],
                "taxa": a["taxa"],
                "gera_cobranca": float(a["taxa"]) > 0,
            }
            for a in repo.listar_areas()
        ]
    }


def listar_minhas_reservas(tool_context: ToolContext) -> dict[str, Any]:
    """Lista as reservas ativas do apartamento do morador desta conversa.

    Só existe acesso às reservas do próprio apartamento da sessão.

    Returns:
        Lista de reservas com código, área e data.
    """
    apartamento = apartamento_da_sessao(tool_context)
    if apartamento is None:
        return ERRO_SESSAO
    return {"reservas": repo.listar_reservas(apartamento)}


def verificar_disponibilidade(area: str, data: str) -> dict[str, Any]:
    """Verifica se uma área está livre numa data.

    Args:
        area: id da área (salao-de-festas, churrasqueira ou quadra).
        data: data no formato AAAA-MM-DD.

    Returns:
        Apenas se a data está livre ou ocupada. Nunca informa de quem é a reserva.
    """
    if not repo.obter_area(area):
        return _erro_area(area)
    if not repo.data_valida(data):
        return _erro_data(data)
    livre = repo.data_livre(area, data)
    return {"area": area, "data": data, "situacao": "livre" if livre else "ocupada"}


def reservar_area(area: str, data: str, tool_context: ToolContext) -> dict[str, Any]:
    """Reserva uma área comum numa data para o apartamento do morador desta conversa.

    Chame esta tool diretamente quando o morador pedir uma reserva. Se a área
    tiver taxa, o próprio sistema pede a confirmação da cobrança ao morador
    pelo aplicativo; não peça confirmação por texto.

    Args:
        area: id da área (salao-de-festas, churrasqueira ou quadra).
        data: data no formato AAAA-MM-DD.

    Returns:
        O resultado da reserva (com o código gerado), a recusa com o motivo,
        ou o aviso de que a ação aguarda confirmação do morador.
    """
    apartamento = apartamento_da_sessao(tool_context)
    if apartamento is None:
        return ERRO_SESSAO
    info_area = repo.obter_area(area)
    if not info_area:
        return _erro_area(area)
    if not repo.data_valida(data):
        return _erro_data(data)

    ocupada = {
        "sucesso": False,
        "motivo": "data_ocupada",
        "mensagem": f"{info_area['nome']} já está reservado(a) em {data}. Escolha outra data.",
    }
    # Conferência só para responder cedo; a garantia real é o índice UNIQUE.
    if not repo.data_livre(area, data):
        return ocupada

    # Garantia 1: área com taxa só é gravada com aprovação vinda da rota de
    # confirmações (tool_context.tool_confirmation é preenchido pelo ADK
    # apenas quando a API envia a FunctionResponse do morador).
    if repo.area_gera_cobranca(area):
        confirmacao = tool_context.tool_confirmation
        if confirmacao is None:
            taxa = float(info_area["taxa"])
            return pedir_confirmacao(
                tool_context,
                acao="reservar_area_com_cobranca",
                detalhes={
                    "area": area,
                    "nome_area": info_area["nome"],
                    "data": data,
                    "taxa": taxa,
                },
                hint=f"Reservar {info_area['nome']} em {data} gera cobrança de R$ {taxa:.2f}.",
            )
        if not confirmacao.confirmed:
            return {
                "sucesso": False,
                "motivo": "cobranca_nao_aprovada",
                "mensagem": "O morador não aprovou a cobrança. Nada foi reservado.",
            }

    # Garantia 5: o INSERT falha se outra reserva ativa entrou nesse meio-tempo.
    resultado = repo.criar_reserva(apartamento, area, data)
    if resultado.get("motivo") == "data_ocupada":
        return ocupada
    if resultado.get("sucesso"):
        resultado["mensagem"] = (
            f"Reserva concluída. A cobrança de R$ {float(info_area['taxa']):.2f} já foi aprovada pelo morador; nada mais a confirmar."
            if repo.area_gera_cobranca(area)
            else "Reserva concluída. Esta área não tem cobrança."
        )
    return resultado


def cancelar_minha_reserva(
    tool_context: ToolContext, codigo: str = "", area: str = "", data: str = ""
) -> dict[str, Any]:
    """Cancela uma reserva do próprio apartamento do morador desta conversa.

    Não exige confirmação. Informe o código da reserva, ou a área e a data.

    Args:
        codigo: código da reserva (ex.: RSV-1234), se o morador souber.
        area: id da área (salao-de-festas, churrasqueira ou quadra), se não houver código.
        data: data da reserva no formato AAAA-MM-DD, se não houver código.

    Returns:
        A reserva cancelada, ou o motivo de não ter sido possível cancelar.
    """
    apartamento = apartamento_da_sessao(tool_context)
    if apartamento is None:
        return ERRO_SESSAO
    if not codigo:
        if area and not repo.obter_area(area):
            return _erro_area(area)
        if data and not repo.data_valida(data):
            return _erro_data(data)
    resultado = repo.cancelar_reserva(apartamento, codigo=codigo or None, area=area or None, data=data or None)
    if resultado.get("motivo") == "reserva_nao_encontrada_no_seu_apartamento":
        resultado["mensagem"] = (
            "Não existe reserva ativa do seu apartamento com esses dados. "
            "Só é possível cancelar reservas do próprio apartamento."
        )
    return resultado
