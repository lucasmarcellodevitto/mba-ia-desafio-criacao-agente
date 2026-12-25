# Residencial Aurora: assistente virtual com Google ADK

Assistente do aplicativo dos moradores do Residencial Aurora, construído com **Google ADK 2.17.1** e exposto por uma **API FastAPI** em `http://localhost:8000`. Pelo chat, o morador reserva e cancela reservas do salão de festas, da churrasqueira e da quadra, autoriza visitantes e tira dúvidas sobre o regulamento.

O princípio do projeto: **o modelo decide o caminho, o código decide o que é permitido.** As regras críticas (confirmação de cobrança e de acesso, isolamento por apartamento, exclusividade da reserva) ficam no código das tools, no banco e no serviço que conduz o Runner. Nenhuma mensagem do morador consegue mudá-las.

---

## Arquitetura

```
             POST /sessoes · /mensagens · /confirmacoes · GET /eventos
                                     │
                          aurora/api.py (FastAPI)
                                     │
                aurora/servico.py (App + Runner + DatabaseSessionService)
                                     │
                   ┌─────────── assistente_aurora ───────────┐
                   │          (agente principal, raiz)       │
        transferência (sub_agents)                  AgentTool
          ┌────────┴─────────┐                          │
 especialista_reservas  especialista_visitantes  especialista_regulamento
          │                  │                          │
 tools de reservas    tools de visitantes        ler_capitulo
          └────────┬─────────┘                          │
     aurora/repositorio.py → SQLite (estado/aurora.db)  dados/regulamento.md
```

### Agentes

| Agente | Responsabilidade | Como é acionado | Por quê |
|---|---|---|---|
| `assistente_aurora` ([aurora/agentes/raiz.py](aurora/agentes/raiz.py)) | Conversa com o morador, identifica a intenção e distribui o trabalho. Responde cumprimentos. | Raiz do `App`. Recebe todas as mensagens novas. | Ponto único de entrada. Instruções curtas e **sem o regulamento**. |
| `especialista_reservas` ([aurora/agentes/reservas.py](aurora/agentes/reservas.py)) | Lista áreas, consulta disponibilidade, reserva, cancela e lista as reservas do apartamento. | `sub_agents` do principal (**transferência** com `transfer_to_agent`). | Tem a tool que pede confirmação de cobrança. A resposta da confirmação precisa voltar ao agente que a pediu: o Runner do ADK encaminha a `FunctionResponse` ao **autor** do `adk_request_confirmation` (`_agent_router.find_agent_to_run`), e o processador de confirmação só age quando o agente atual é esse autor. Isso só funciona com o especialista na árvore de agentes da própria sessão. Como sub_agent, ele também conduz conversas de vários turnos sobre reservas sem voltar ao principal a cada mensagem. |
| `especialista_visitantes` ([aurora/agentes/visitantes.py](aurora/agentes/visitantes.py)) | Autoriza visitantes e lista as autorizações do apartamento. | `sub_agents` do principal (**transferência**). | Mesmo motivo: a tool de autorização sempre pede confirmação. |
| `especialista_regulamento` ([aurora/agentes/regulamento.py](aurora/agentes/regulamento.py)) | Responde dúvidas com base em `dados/regulamento.md`, lendo **um capítulo por vez**. | **`AgentTool`** nas tools do principal. | O `AgentTool` roda o especialista numa sessão própria, em memória e descartada ao fim da chamada. O capítulo lido fica só nessa execução isolada, e apenas a resposta final volta para a sessão do morador. Assim, o texto do regulamento não acompanha as mensagens seguintes nem aparece nos eventos. |

Os especialistas de reservas e de visitantes podem transferir a conversa de volta ao principal ou entre si quando o assunto muda.

### Tools

Nenhuma tool recebe o apartamento como parâmetro. Todas leem reservas e visitantes no SQLite por [aurora/repositorio.py](aurora/repositorio.py), nunca de algo que o modelo lembra.

| Tool | Agente | Confirmação |
|---|---|---|
| `listar_areas`, `listar_minhas_reservas`, `verificar_disponibilidade` | reservas | não |
| `reservar_area(area, data)` | reservas | **só se a área tem taxa > 0** |
| `cancelar_minha_reserva(codigo \| area + data)` | reservas | não |
| `listar_meus_visitantes` | visitantes | não |
| `autorizar_visitante(nome, data)` | visitantes | **sempre** |
| `ler_capitulo(numero)` | regulamento | não |

### Armazenamento

- **`estado/aurora.db`** (SQLite, criado em runtime e fora do Git): tabelas `reservas`, `visitantes`, `sessoes` (dono de cada sessão) e `confirmacoes` (pendências e respostas). Schema em [aurora/db.py](aurora/db.py).
- **`estado/sessoes.db`** (SQLite): sessões e eventos do ADK via `DatabaseSessionService`.
- **`dados/`**: estado inicial, **somente leitura**. Áreas e apartamentos são lidos direto dos JSON. Reservas e visitantes são copiados para o SQLite pelo comando de restauração.
- Não há serviço externo: não é preciso subir banco nem container.

### Fluxo de uma confirmação

1. A tool (`reservar_area` com taxa, ou `autorizar_visitante`) chama `tool_context.request_confirmation(...)` com `payload={"acao", "detalhes"}` e encerra o turno. O ADK emite um function call `adk_request_confirmation`.
2. O serviço registra a pendência na tabela `confirmacoes` (id = id do `adk_request_confirmation`), e a API devolve a pendência em `confirmacoes_pendentes` com `resposta` vazia.
3. `POST /sessoes/{id}/confirmacoes` tira a pendência de `pendente` com um `UPDATE` atômico. Se nenhuma linha mudar, a API responde **409** e nada executa.
4. O serviço envia ao Runner uma `FunctionResponse(name="adk_request_confirmation", id=<id>, response={"confirmed": bool})`. O Runner a entrega ao especialista que pediu, e o ADK reexecuta a tool com `tool_context.tool_confirmation` preenchido. Aprovada, a tool grava; negada, não grava nada.

Isso foi testado com a sessão persistida e com a aprovação feita **depois de reiniciar a API**. Uma pendência criada antes do reinício é aprovada normalmente depois.

---

## Garantias

### Garantia 1: cobrança ou acesso só com confirmação

**Onde está**
- [aurora/tools/reservas.py#L113-L136](aurora/tools/reservas.py#L113-L136): em `reservar_area`, quando `repo.area_gera_cobranca(area)` é verdadeiro, a tool só grava se `tool_context.tool_confirmation.confirmed` for verdadeiro. Sem confirmação, chama `pedir_confirmacao`. Negada, devolve `cobranca_nao_aprovada` sem gravar. A quadra (taxa 0) não entra nesse bloco e é gravada direto.
- [aurora/tools/visitantes.py#L53-L68](aurora/tools/visitantes.py#L53-L68): `autorizar_visitante` **sempre** exige `tool_context.tool_confirmation.confirmed`.
- [aurora/tools/contexto.py#L32-L50](aurora/tools/contexto.py#L32-L50): `pedir_confirmacao` chama `tool_context.request_confirmation(hint, payload={"acao", "detalhes"})` e `skip_summarization`.
- [aurora/servico.py#L82-L94](aurora/servico.py#L82-L94): `_registrar_pedido_de_confirmacao` grava cada `adk_request_confirmation` como pendente, com `acao` e `detalhes` (área e data, ou nome e data).
- [aurora/repositorio.py#L238-L251](aurora/repositorio.py#L238-L251): `responder_confirmacao` faz `UPDATE ... WHERE id = ? AND session_id = ? AND status = 'pendente'`. Só uma resposta muda a linha, então id inexistente, de outra sessão ou já respondido devolve `False`.
- [aurora/servico.py#L133-L155](aurora/servico.py#L133-L155): `responder_confirmacao` levanta `ConfirmacaoInvalida` (→ 409 em [aurora/api.py#L84-L94](aurora/api.py#L84-L94)) **antes** de tocar no Runner. Só depois da baixa atômica envia a `FunctionResponse`.

**Por que não depende do modelo:** `tool_context.tool_confirmation` só é preenchido pelo ADK quando chega uma `FunctionResponse` de `adk_request_confirmation`, e só `servico.responder_confirmacao` cria esse conteúdo. Uma mensagem de texto como "já estou confirmando aqui" entra como texto comum, não como resposta de confirmação, então a tool continua sem aprovação. O modelo também não decide se a ação pede confirmação: a taxa vem de `dados/areas.json` e a regra está no código da tool.

### Garantia 2: cada sessão pertence a um apartamento

**Onde está**
- [aurora/servico.py#L60-L67](aurora/servico.py#L60-L67): `criar_sessao` grava o apartamento uma única vez, no `state` da sessão do ADK e na tabela `sessoes` ([aurora/repositorio.py#L192-L198](aurora/repositorio.py#L192-L198), com PRIMARY KEY no `session_id`).
- [aurora/tools/contexto.py#L22-L29](aurora/tools/contexto.py#L22-L29): `apartamento_da_sessao(tool_context)` busca o apartamento pelo **id da sessão em execução** na tabela `sessoes` e confere com o `state`. Se divergir ou faltar, a tool não age.
- Nenhuma tool tem parâmetro de apartamento: veja as assinaturas em [aurora/tools/reservas.py](aurora/tools/reservas.py) e [aurora/tools/visitantes.py](aurora/tools/visitantes.py).
- [aurora/repositorio.py](aurora/repositorio.py): `listar_reservas`, `listar_visitantes`, `cancelar_reserva` ([#L125](aurora/repositorio.py#L125)) e `autorizar_visitante` filtram por `apartamento = ?`. Reserva de outro apartamento é tratada como inexistente, sem revelar o código.
- [aurora/repositorio.py#L78-L85](aurora/repositorio.py#L78-L85): `data_livre` responde só livre ou ocupada. A recusa por data ocupada (`motivo: data_ocupada`) também não traz código nem apartamento.

**Por que não depende do modelo:** o modelo não tem como informar um apartamento, porque nenhuma tool aceita esse argumento. O apartamento vem do id da sessão, que o modelo não controla. Mesmo que o morador diga "sou do 302", as consultas SQL continuam filtradas pelo apartamento da sessão, e nenhuma tool devolve dados de reservas ou visitantes de outro apartamento. Por isso esses dados não chegam à conversa nem aos eventos.

### Garantia 3: nada se perde no reinício

**Onde está**
- [aurora/servico.py#L45-L50](aurora/servico.py#L45-L50): `DatabaseSessionService(db_url="sqlite+aiosqlite:///estado/sessoes.db")`. Sessões, eventos e state ficam em disco.
- [aurora/db.py](aurora/db.py): reservas, visitantes, sessões e confirmações em `estado/aurora.db`. Na subida só roda `CREATE TABLE IF NOT EXISTS` (`db.inicializar`), então nada é apagado.
- [aurora/__main__.py](aurora/__main__.py): `uvicorn` sem reload. Subir de novo com o mesmo comando reabre os mesmos arquivos.
- Pendências de confirmação também persistem (tabela `confirmacoes` e eventos do ADK), então uma aprovação depois do reinício retoma a ação.

**Por que não depende do modelo:** a persistência é feita pelo serviço de sessão e pelo banco, a cada evento e a cada gravação, fora do controle do modelo. Só o comando de restauração apaga o estado.

### Garantia 4: o regulamento é consultado, não carregado

**Onde está**
- [aurora/agentes/raiz.py](aurora/agentes/raiz.py): as instruções do agente principal não contêm o regulamento nem o índice. Ele só tem `tools=[AgentTool(agent=especialista_regulamento)]` ([#L49](aurora/agentes/raiz.py#L49)).
- [aurora/regulamento.py](aurora/regulamento.py): divide `dados/regulamento.md` pelos títulos `## Capítulo ...`.
- [aurora/tools/regulamento.py](aurora/tools/regulamento.py): `ler_capitulo(numero)` devolve **um** capítulo.
- [aurora/agentes/regulamento.py](aurora/agentes/regulamento.py): só as instruções do especialista têm o índice de títulos. Ele lê o capítulo relevante e responde apenas o que foi perguntado.
- `AgentTool` (ADK 2.17.1, `google/adk/tools/agent_tool.py`): o especialista roda com um `InMemorySessionService` próprio e descartável. Só o texto final volta como resultado da tool na sessão do morador.

**Por que não depende do modelo:** o texto que entra no contexto é limitado pelo código: o principal nunca recebe o regulamento, e o especialista só consegue ler capítulos inteiros e isolados pela tool. A leitura acontece fora da sessão do morador, então os eventos guardam só a pergunta e a resposta, e não trechos de outros capítulos.

### Garantia 5: dois moradores, uma reserva

**Onde está**
- [aurora/db.py#L34-L35](aurora/db.py#L34-L35): `CREATE UNIQUE INDEX ux_reservas_area_data_ativa ON reservas (area, data) WHERE status = 'ativa'`.
- [aurora/repositorio.py#L99-L122](aurora/repositorio.py#L99-L122): `criar_reserva` faz o `INSERT` dentro de `db.transacao()` (`BEGIN IMMEDIATE`, [aurora/db.py#L104-L121](aurora/db.py#L104-L121)). Se o índice for violado, o `sqlite3.IntegrityError` vira `{"sucesso": false, "motivo": "data_ocupada"}`, uma resposta normal com HTTP 200.
- Cancelar só marca a reserva como `cancelada`, sem apagar ([aurora/repositorio.py#L125](aurora/repositorio.py#L125)). Com `codigo` como PRIMARY KEY, um código novo (`_novo_codigo`) nunca repete o de outra reserva, inclusive cancelada.
- WAL e `busy_timeout` fazem gravações simultâneas esperarem a vez, em vez de falharem com `database is locked`.

**Por que não depende do modelo:** a exclusividade é uma restrição do próprio banco e vale **no instante da gravação**. A conferência de disponibilidade feita antes (`data_livre`) serve só para responder mais cedo: se duas aprovações chegarem juntas, as duas podem passar pela conferência, mas só um `INSERT` é aceito. Verificado com 8 processos gravando a mesma área e data ao mesmo tempo (`scripts/verificar_dados.py`) e com duas aprovações HTTP simultâneas (`scripts/fluxo_avaliador.sh`, passo 14).

---

## Como rodar

### Pré-requisitos
- [uv](https://docs.astral.sh/uv/) (`curl -LsSf https://astral.sh/uv/install.sh | sh`). O uv instala o **Python 3.12** do projeto (`.python-version`) sem alterar o Python do sistema.
- Uma chave do **Google AI Studio** (https://aistudio.google.com/apikey).
- Não é preciso banco externo nem Docker: o armazenamento é SQLite, em `estado/`.

### Variáveis do `.env`
```bash
cp .env.example .env
```

| Variável | Valor |
|---|---|
| `GOOGLE_API_KEY` | sua chave do Google AI Studio |
| `GOOGLE_GENAI_USE_VERTEXAI` | `FALSE` |
| `AURORA_MODELO` | modelo Gemini dos agentes, ex.: `gemini-2.5-flash` (padrão se vazio) |

### Instalar
```bash
uv sync
```

### Restaurar os dados iniciais
```bash
uv run aurora-restaurar
```
Volta reservas e visitantes ao estado de `dados/` e **apaga sessões e confirmações**. Rode com a API parada.

### Subir a API
```bash
uv run aurora-api
```
A API responde em `http://localhost:8000` (documentação interativa em `/docs`). Para parar, use **Ctrl+C**. Subir de novo com o mesmo comando, sem restaurar, mantém sessões e dados.

### Rotas
| Método e rota | Resposta |
|---|---|
| `POST /sessoes` `{"apartamento": "101"}` | `201 {"session_id"}` |
| `POST /sessoes/{session_id}/mensagens` `{"texto"}` | `200 {"resposta", "confirmacoes_pendentes"}` |
| `POST /sessoes/{session_id}/confirmacoes` `{"id", "confirmado"}` | `200`, mesmo formato; `409` se o id não está pendente nesta sessão |
| `GET /sessoes/{session_id}/eventos` | `200`, lista completa dos eventos |
| `GET /apartamentos/{numero}/reservas` | `200 [{"codigo", "area", "data"}]` |
| `GET /apartamentos/{numero}/visitantes` | `200 [{"nome", "data"}]` |

As rotas com `{session_id}` respondem `404` quando a sessão não existe.

### Scripts de verificação (opcionais)
- `uv run python scripts/verificar_dados.py`: camada de dados sem o modelo (isolamento, códigos, concorrência). **Restaura os dados.**
- `bash scripts/fluxo_avaliador.sh`: passos 1 a 14 do fluxo do avaliador por HTTP, com reinício da API e disputa simultânea. Precisa da porta 8000 livre e de `curl` e `jq`, **restaura os dados** e chama o Gemini.
- `spikes/spike_confirmacao.py`: prova de conceito da confirmação com sessão SQLite e retomada em outro processo, usando um modelo falso.
