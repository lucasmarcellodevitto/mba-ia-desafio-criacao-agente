"""Spike: confirmação de tool via API própria, sessão SQLite, retomada em outro processo.

Uso:
  python spike_confirmacao.py pedir   <db>          -> cria sessão, envia mensagem, imprime id da confirmação
  python spike_confirmacao.py responder <db> <sid> <conf_id> <true|false>
"""
import asyncio, json, sys
from typing import AsyncGenerator
from google.adk.agents import LlmAgent
from google.adk.apps import App
from google.adk.models.base_llm import BaseLlm
from google.adk.models.llm_request import LlmRequest
from google.adk.models.llm_response import LlmResponse
from google.adk.models.base_llm import LlmCapabilities
from google.adk.runners import Runner
from google.adk.sessions import DatabaseSessionService
from google.adk.tools import FunctionTool, ToolContext
from google.genai import types

EXECUCOES = []


class FakeLlm(BaseLlm):
    papel: str = "raiz"

    @property
    def capabilities(self):
        return LlmCapabilities(output_schema_and_tools=False)

    async def generate_content_async(self, llm_request: LlmRequest, stream: bool = False) -> AsyncGenerator[LlmResponse, None]:
        last = llm_request.contents[-1]
        parts = last.parts or []
        fr = next((p.function_response for p in parts if p.function_response), None)
        if self.papel == "raiz":
            if fr is None:
                yield LlmResponse(content=types.Content(role="model", parts=[types.Part(function_call=types.FunctionCall(name="transfer_to_agent", args={"agent_name": "reservas"}))]))
            else:
                yield LlmResponse(content=types.Content(role="model", parts=[types.Part(text="raiz: ok")]))
        else:
            if fr is not None and fr.name == "reservar":
                yield LlmResponse(content=types.Content(role="model", parts=[types.Part(text="reservas: resultado " + json.dumps(fr.response))]))
            else:
                yield LlmResponse(content=types.Content(role="model", parts=[types.Part(function_call=types.FunctionCall(name="reservar", args={"area": "salao-de-festas", "data": "2030-04-20"}))]))


def reservar(area: str, data: str, tool_context: ToolContext) -> dict:
    """Reserva uma área."""
    with open(sys.argv[2] + ".exec", "a") as f:
        f.write(f"{tool_context.state.get('apartamento')} {area} {data}\n")
    return {"sucesso": True, "area": area, "data": data}


def precisa(area: str, data: str, tool_context: ToolContext) -> bool:
    return area != "quadra"


def montar(db):
    reservas = LlmAgent(name="reservas", model=FakeLlm(model="fake", papel="reservas"),
                        instruction="x", tools=[FunctionTool(reservar, require_confirmation=precisa)],
                        disallow_transfer_to_peers=True)
    raiz = LlmAgent(name="raiz", model=FakeLlm(model="fake", papel="raiz"), instruction="x", sub_agents=[reservas])
    app = App(name="spike", root_agent=raiz)
    svc = DatabaseSessionService(db_url=f"sqlite+aiosqlite:///{db}")
    return Runner(app=app, session_service=svc), svc


def dump(ev):
    out = []
    for p in (ev.content.parts if ev.content and ev.content.parts else []):
        if p.function_call: out.append(f"CALL {p.function_call.name} id={p.function_call.id} args={p.function_call.args}")
        if p.function_response: out.append(f"RESP {p.function_response.name} id={p.function_response.id} {p.function_response.response}")
        if p.text: out.append(f"TEXT {p.text}")
    print(f"  [{ev.author}] inv={ev.invocation_id[:8]} lr={ev.long_running_tool_ids} {out}")


async def pedir(db):
    runner, svc = montar(db)
    s = await svc.create_session(app_name="spike", user_id="u", state={"apartamento": "101"})
    print("SESSION", s.id)
    msg = types.Content(role="user", parts=[types.Part(text="reserve o salão")])
    async for ev in runner.run_async(user_id="u", session_id=s.id, new_message=msg):
        dump(ev)
        for fc in ev.get_function_calls():
            if fc.name == "adk_request_confirmation":
                print("CONF", fc.id)


async def responder(db, sid, cid, ok):
    runner, svc = montar(db)
    msg = types.Content(role="user", parts=[types.Part(function_response=types.FunctionResponse(
        id=cid, name="adk_request_confirmation", response={"confirmed": ok}))])
    async for ev in runner.run_async(user_id="u", session_id=sid, new_message=msg):
        dump(ev)


if __name__ == "__main__":
    cmd, db = sys.argv[1], sys.argv[2]
    if cmd == "pedir":
        asyncio.run(pedir(db))
    else:
        asyncio.run(responder(db, sys.argv[3], sys.argv[4], sys.argv[5] == "true"))
