"""Modelo Gemini compartilhado pelos agentes."""

from google.adk.models import Gemini
from google.genai import types

from aurora.config import MODELO


def criar_modelo() -> Gemini:
    # Retentativas com backoff para erros transitórios (429/5xx) do Gemini.
    return Gemini(
        model=MODELO,
        retry_options=types.HttpRetryOptions(attempts=5, initial_delay=2, max_delay=30),
    )
