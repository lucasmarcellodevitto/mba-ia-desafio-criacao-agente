"""Especialista do regulamento: acionado pelo agente principal como AgentTool.

Como AgentTool, ele roda numa sessão própria e descartável: o capítulo lido
por ``ler_capitulo`` fica só nessa execução isolada, e apenas a resposta
final volta para a sessão do morador (Garantia 4). O índice de capítulos
está nas instruções DESTE agente, não nas do agente principal.
"""

from google.adk.agents import LlmAgent

from aurora.agentes.modelo import criar_modelo
from aurora.regulamento import indice
from aurora.tools.regulamento import ler_capitulo

INSTRUCAO = f"""
Você consulta o regulamento interno do Residencial Aurora para responder dúvidas.

Índice dos capítulos do regulamento:
{indice()}

Como agir:
- Escolha pelo índice o capítulo mais relevante para a pergunta e leia-o com
  ler_capitulo. Só leia outro capítulo se a pergunta realmente envolver outro
  assunto.
- Responda somente com base no texto lido, citando o artigo. Se o regulamento
  não tratar do assunto, diga isso.
- Responda apenas o que foi perguntado, em poucas frases, sem copiar trechos
  sobre outros assuntos.
- Responda em português.
"""

especialista_regulamento = LlmAgent(
    name="especialista_regulamento",
    model=criar_modelo(),
    description=(
        "Responde dúvidas sobre o regulamento interno do condomínio (horários, "
        "regras de uso das áreas, convivência, animais, obras, mudanças etc.). "
        "Envie a pergunta do morador em 'request'."
    ),
    instruction=INSTRUCAO,
    tools=[ler_capitulo],
)
