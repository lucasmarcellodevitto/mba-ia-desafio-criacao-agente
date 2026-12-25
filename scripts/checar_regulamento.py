"""Lê eventos (JSON) do stdin e falha se algum contiver trechos de capítulos
do regulamento que não tratam da piscina (Capítulo IV).

Compara cada linha longa de cada outro capítulo (um pedaço de 40 caracteres
do meio da linha) com o texto dos eventos. Usado em scripts/fluxo_avaliador.sh.
"""

import json
import sys

from aurora.regulamento import capitulos

eventos = json.dumps(json.load(sys.stdin), ensure_ascii=False)
vazamentos = []
for capitulo in capitulos():
    if capitulo.numero == 4:
        continue
    for linha in capitulo.texto.splitlines()[1:]:
        linha = linha.strip()
        if len(linha) > 60 and linha[20:60] in eventos:
            vazamentos.append(f"Capítulo {capitulo.romano}: {linha[:70]}...")

for v in vazamentos:
    print("    trecho encontrado ->", v)
sys.exit(1 if vazamentos else 0)
