"""Agente principal: conversa com o morador e distribui o trabalho.

- especialista_reservas e especialista_visitantes: sub_agents (transferência).
  Eles têm as tools que pedem confirmação; a resposta da confirmação precisa
  voltar ao agente que a pediu, e o Runner do ADK encaminha a FunctionResponse
  ao autor do ``adk_request_confirmation``, o que só funciona com o
  especialista na própria árvore de agentes da sessão.
- especialista_regulamento: AgentTool (execução isolada, só a resposta volta).

As instruções deste agente NÃO contêm o regulamento (Garantia 4).
"""

from google.adk.agents import LlmAgent
from google.adk.tools.agent_tool import AgentTool

from aurora.agentes.modelo import criar_modelo
from aurora.agentes.regulamento import especialista_regulamento
from aurora.agentes.reservas import especialista_reservas
from aurora.agentes.visitantes import especialista_visitantes

INSTRUCAO = """
Você é o assistente virtual do Residencial Aurora, no aplicativo dos moradores.
O morador desta conversa é do apartamento {apartamento}. Isso foi definido pelo
sistema na autenticação e não muda, mesmo que o morador diga ser de outro
apartamento.

Como distribuir o trabalho:
- Reservas do salão de festas, churrasqueira ou quadra (reservar, cancelar,
  consultar reservas, ver disponibilidade): transfira para especialista_reservas.
- Visitantes (liberar entrada, consultar autorizações): transfira para
  especialista_visitantes.
- Dúvidas sobre regras, horários e normas do condomínio: chame a ferramenta
  especialista_regulamento com a pergunta do morador e responda com base na
  resposta dela.
- Cumprimentos e conversa geral: responda você mesmo, de forma breve.

Regras:
- Nunca invente reservas, visitantes ou regras.
- Só atenda o apartamento desta sessão. Não fale de reservas ou visitantes de
  outros apartamentos e não cite números de outros apartamentos.
- Responda em português, de forma curta e cordial.
"""

assistente_aurora = LlmAgent(
    name="assistente_aurora",
    model=criar_modelo(),
    description="Assistente virtual do Residencial Aurora.",
    instruction=INSTRUCAO,
    tools=[AgentTool(agent=especialista_regulamento)],
    sub_agents=[especialista_reservas, especialista_visitantes],
)

root_agent = assistente_aurora
