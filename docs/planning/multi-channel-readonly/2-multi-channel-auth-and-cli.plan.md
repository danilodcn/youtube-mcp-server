# Plano 2: Autenticação multi-canal (base PR #19), CLI e `youtube_list_channels`

Spec: [spec.md](./spec.md)

## Objetivo

Implementar armazenamento e resolução de múltiplos canais em `~/.youtube-mcp/channels/<channel_id>/`, subcomandos CLI (`login`, `channels`, `logout`) com seleção de permissões de escrita por canal, wrapper com `contextvar` no `server.py` para injetar o parâmetro `channel` em todas as tools autenticadas, e a tool MCP `youtube_list_channels`.

## Pronto quando

- `uv run --extra dev pytest` verde (todos os testes originais + Plano 1 + novos testes multi-canal).
- `uv run --extra dev ruff check src tests` verde sem erros.

## Tarefas

### 1. Criar `accounts.py` para armazenamento, lookup e migração de canais

Arquivos:
- Criar: `src/youtube_mcp/accounts.py`
- Criar: `tests/test_channels.py`

Passos:
- [x] Escrever testes em `tests/test_channels.py` cobrindo:
  - Salvar e listar canais em `channels/<channel_id>/` (token + `meta.json` com `channel_id`, `title`, `handle`).
  - Lookup por `channel_id`, `@handle` (case-insensitive, com ou sem `@`) e `title`.
  - Resolução sem `channel`: retorna o único canal quando há 1; levanta erro listando canais disponíveis quando há 2+; faz fallback de leitura para `token.json` legado quando `channels/` está vazio.
  - Remoção de canal (`logout`) por handle, título ou ID.
- [x] Rodar `uv run --extra dev pytest tests/test_channels.py` e ver falhar.
- [x] Implementar `ChannelStore` / funções de gerenciamento em `src/youtube_mcp/accounts.py` seguindo o desenho do PR #19, incluindo leitura local de status do token (`valid`/`expired`) e grupos de escrita concedidos (sem chamadas de rede).
- [x] Rodar `uv run --extra dev pytest tests/test_channels.py` e `uv run --extra dev ruff check src/youtube_mcp/accounts.py tests/test_channels.py`.
- [x] Commit: `feat: add multi-channel account store and lookup`

### 2. Integrar `contextvar` e robustez OAuth em `auth.py`

Arquivos:
- Alterar: `src/youtube_mcp/auth.py`
- Alterar: `tests/test_channels.py`

Passos:
- [x] Escrever testes em `tests/test_channels.py` verificando:
  - `YouTubeAuth` lê o canal ativo via `contextvar` (`current_channel`) e mantém cache de credenciais indexado por `channel_id` (nunca reutilizando o token do canal anterior ao trocar o `contextvar`).
  - Chamada de tool com token de canal expirado sem refresh válido levanta `AuthError` orientando rodar `youtube-studio-mcp login` (nunca abre navegador).
  - `login_channel(write_groups=...)` redireciona output do OAuth para `stderr`, usa `timeout_seconds=300`, solicita os escopos resolvidos para aquele canal, consulta `channels.list(mine=True)` para obter `channel_id`/`title`/`handle` e persiste em `channels/<channel_id>/`.
- [x] Rodar `uv run --extra dev pytest tests/test_channels.py` e ver falhar.
- [x] Atualizar `src/youtube_mcp/auth.py` com `current_channel` (`ContextVar`), resolução via `ChannelStore`, bloqueio de browser interativo dentro de chamadas MCP e método `login_channel(write_groups=...)`.
- [x] Rodar `uv run --extra dev pytest tests/test_auth.py tests/test_channels.py` e `uv run --extra dev ruff check src/youtube_mcp/auth.py`.
- [x] Commit: `feat: wire contextvar multi-channel credentials and safe oauth flow`

### 3. Wrapper de `channel` no `server.py`, `youtube_list_channels` e auth tools

Arquivos:
- Alterar: `src/youtube_mcp/server.py`
- Alterar: `tests/test_channels.py`

Passos:
- [x] Escrever testes em `tests/test_channels.py` verificando:
  - Todas as tools autenticadas expõem o parâmetro opcional `channel: str | None = None` na assinatura registrada no MCP (`__signature__` e `__annotations__` atualizados para o schema do FastMCP), excluindo `youtube_list_channels`, `youtube_compare_channels`, `youtube_auth`, `youtube_auth_status` e `youtube_get_transcript`.
  - Chamar uma tool passando `channel="@canalA"` define o `contextvar` apenas durante aquela chamada, inclui `signed_in_as` no resultado e restaura o contexto ao final.
  - `youtube_list_channels()` retorna lista de canais locais (`channel_id`, `title`, `handle`, `status`, `write_groups`) sem chamar APIs do Google.
  - `youtube_auth()` orienta usar `youtube-studio-mcp login` (sem abrir browser) e `youtube_auth_status()` retorna resumo dos canais + cota.
- [x] Rodar `uv run --extra dev pytest tests/test_channels.py` e ver falhar.
- [x] Implementar o wrapper de injeção de `channel` + `signed_in_as`, a tool `youtube_list_channels` e atualizar `youtube_auth`/`youtube_auth_status` em `src/youtube_mcp/server.py`.
- [x] Rodar `uv run --extra dev pytest` e `uv run --extra dev ruff check src tests`.
- [x] Commit: `feat: add per-call channel wrapper and youtube_list_channels tool`

### 4. Subcomandos CLI (`login`, `channels`, `logout`)

Arquivos:
- Alterar: `src/youtube_mcp/server.py`
- Alterar: `tests/test_channels.py`

Passos:
- [x] Escrever testes em `tests/test_channels.py` verificando que `main()` reconhece `login [--write-groups ...]`, `channels` e `logout <channel>`, e sem subcomando sobe `mcp.run()`.
- [x] Rodar `uv run --extra dev pytest tests/test_channels.py` e ver falhar.
- [x] Implementar o parser de subcomandos CLI em `src/youtube_mcp/server.py`.
- [x] Rodar `uv run --extra dev pytest` e `uv run --extra dev ruff check src tests`.
- [x] Commit: `feat: add cli subcommands for multi-channel login, channels, and logout`

## Divergências

- Tarefas 1 e 2: comandos de teste e lint foram executados com `.venv/bin/pytest` e `.venv/bin/ruff`, conforme instrução do usuário, em vez de `uv run`.
- Tarefa 3: o gate completo foi adiado para o fim do Plano 2, conforme instrução do usuário; testes focados e Ruff dos arquivos afetados passaram antes do commit da tarefa.
- Tarefa 4: o gate completo também foi adiado para o fim do Plano 2, conforme instrução do usuário; testes focados e Ruff dos arquivos afetados passaram antes do commit da tarefa.
- Revisão final: corrigida a validação de grupos de escrita para ler credenciais do canal ativo, evitando reutilizar permissões em cache de outro canal; coberta por teste de regressão.
