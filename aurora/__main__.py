"""Sobe a API: ``uv run aurora-api`` (ou ``uv run python -m aurora``).

Responde em http://localhost:8000. Para parar, Ctrl+C. Sem auto-reload:
subir de novo com o mesmo comando retoma sessões e dados gravados.
"""

import logging
import os

import uvicorn


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    # Silencia avisos repetitivos do ADK que não afetam o funcionamento.
    logging.getLogger("google_adk").setLevel(logging.ERROR)
    uvicorn.run(
        "aurora.api:app",
        host=os.getenv("AURORA_HOST", "0.0.0.0"),
        port=int(os.getenv("AURORA_PORTA", "8000")),
        reload=False,
    )


if __name__ == "__main__":
    main()
