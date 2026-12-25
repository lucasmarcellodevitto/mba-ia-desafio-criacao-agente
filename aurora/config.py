"""Configuração central: caminhos do projeto e variáveis de ambiente."""

import os
from pathlib import Path

from dotenv import load_dotenv

RAIZ_PROJETO = Path(__file__).resolve().parent.parent

load_dotenv(RAIZ_PROJETO / ".env")

# Estado inicial do condomínio (somente leitura, nunca é alterado).
DADOS_DIR = RAIZ_PROJETO / "dados"

# Estado mutável gerado em runtime (ignorado pelo Git).
ESTADO_DIR = RAIZ_PROJETO / "estado"
DB_CONDOMINIO = ESTADO_DIR / "aurora.db"
DB_SESSOES = ESTADO_DIR / "sessoes.db"

APP_NOME = "residencial_aurora"
MODELO = os.getenv("AURORA_MODELO") or "gemini-2.5-flash"
