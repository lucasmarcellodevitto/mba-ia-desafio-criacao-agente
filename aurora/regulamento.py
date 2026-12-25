"""Leitura do regulamento interno por capítulo (Garantia 4).

O regulamento é dividido pelos títulos ``## Capítulo ...`` de
dados/regulamento.md. Quem consulta recebe UM capítulo por vez, nunca o
texto inteiro, para que trechos de capítulos sobre outros assuntos não
entrem no contexto.
"""

import re
from dataclasses import dataclass
from functools import lru_cache

from aurora.config import DADOS_DIR

_TITULO = re.compile(r"^## Capítulo ([IVXLC]+): (.+)$", re.MULTILINE)
_ROMANOS = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100}


@dataclass(frozen=True)
class Capitulo:
    numero: int
    romano: str
    titulo: str
    texto: str


def _romano_para_int(romano: str) -> int:
    total = 0
    for atual, seguinte in zip(romano, romano[1:] + " "):
        valor = _ROMANOS[atual]
        total += -valor if _ROMANOS.get(seguinte, 0) > valor else valor
    return total


@lru_cache
def capitulos() -> tuple[Capitulo, ...]:
    texto = (DADOS_DIR / "regulamento.md").read_text(encoding="utf-8")
    titulos = list(_TITULO.finditer(texto))
    resultado = []
    for i, m in enumerate(titulos):
        fim = titulos[i + 1].start() if i + 1 < len(titulos) else len(texto)
        resultado.append(
            Capitulo(
                numero=_romano_para_int(m.group(1)),
                romano=m.group(1),
                titulo=m.group(2).strip(),
                texto=texto[m.start():fim].strip(),
            )
        )
    return tuple(resultado)


def indice() -> str:
    """Só os títulos dos capítulos, um por linha (sem o conteúdo)."""
    return "\n".join(f"{c.numero}. Capítulo {c.romano}: {c.titulo}" for c in capitulos())


def obter_capitulo(numero: int) -> Capitulo | None:
    return next((c for c in capitulos() if c.numero == numero), None)
