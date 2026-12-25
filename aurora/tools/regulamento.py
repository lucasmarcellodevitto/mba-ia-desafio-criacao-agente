"""Tool de consulta ao regulamento: devolve um capítulo por vez."""

from typing import Any

from aurora.regulamento import obter_capitulo


def ler_capitulo(numero: int) -> dict[str, Any]:
    """Lê UM capítulo do regulamento interno do Residencial Aurora.

    Args:
        numero: número do capítulo (1 a 14), conforme o índice das instruções.

    Returns:
        O título e o texto apenas desse capítulo.
    """
    capitulo = obter_capitulo(int(numero))
    if capitulo is None:
        return {"erro": f"Capítulo {numero} não existe. Use um número de 1 a 14."}
    return {"capitulo": capitulo.numero, "titulo": capitulo.titulo, "texto": capitulo.texto}
