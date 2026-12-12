# Plano 1: Modo somente leitura por padrão e grupos de escrita opcionais

Spec: [spec.md](./spec.md)

## Objetivo

Alterar os escopos OAuth padrão para somente leitura (mantendo `youtube.force-ssl` para leitura de comentários), introduzir a configuração `YOUTUBE_MCP_WRITE_GROUPS` para habilitar grupos de tools de escrita/destrutivas opcionalmente, e validar escopos em runtime antes de executar operações de escrita.

## Pronto quando

- `uv run --extra dev pytest` verde (todos os testes originais + novos testes de escopos e registro condicional).
- `uv run --extra dev ruff check src tests` verde sem erros.

## Tarefas

### 1. Separar escopos readonly e write groups em `auth.py`

Arquivos:
- Alterar: `src/youtube_mcp/auth.py`
- Alterar: `tests/test_auth.py`

Passos:
- [x] Escrever testes em `tests/test_auth.py` verificando:
  - `READONLY_SCOPES` contém exatamente `youtube.readonly`, `youtube.force-ssl`, `yt-analytics.readonly`, `yt-analytics-monetary.readonly`.
  - `resolve_scopes(write_groups)` sem grupos retorna apenas `READONLY_SCOPES`; com `["playlists"]` adiciona `youtube`; com `["publishing"]` adiciona `youtube` e `youtube.upload`; com `["reporting"]` não adiciona escopos extras (lista vazia em `WRITE_GROUP_SCOPES["reporting"]`); com `["all"]` adiciona todos os escopos de escrita; ignora espaços/case e rejeita grupos inválidos com `ValueError`.
  - `YouTubeAuth` aceita `write_groups` (padrão vazio = readonly) e `_has_required_scopes` verifica contra os escopos resolvidos da instância (não mais uma lista fixa de escrita).
- [x] Rodar `uv run --extra dev pytest tests/test_auth.py` e ver os novos testes falharem.
- [x] Implementar `READONLY_SCOPES`, `WRITE_GROUP_SCOPES`, `VALID_WRITE_GROUPS`, `parse_write_groups(raw)` e `resolve_scopes(write_groups)` em `src/youtube_mcp/auth.py`, atualizando `YouTubeAuth` para usar escopos resolvidos (mantendo `SCOPES = READONLY_SCOPES` para compatibilidade).
- [x] Rodar `uv run --extra dev pytest tests/test_auth.py` e `uv run --extra dev ruff check src/youtube_mcp/auth.py tests/test_auth.py`.
- [x] Commit: `feat: default to readonly oauth scopes with optional write groups`

### 2. Registro condicional de tools de escrita via `YOUTUBE_MCP_WRITE_GROUPS`

Arquivos:
- Alterar: `src/youtube_mcp/server.py`
- Alterar: `src/youtube_mcp/tools/publishing.py`
- Alterar: `src/youtube_mcp/tools/playlists.py`
- Alterar: `src/youtube_mcp/tools/comments.py`
- Alterar: `src/youtube_mcp/tools/reporting.py`
- Criar: `tests/test_write_groups.py`

Passos:
- [x] Escrever testes em `tests/test_write_groups.py` verificando:
  - Com `YOUTUBE_MCP_WRITE_GROUPS` ausente/vazia, nenhuma das 13 tools de escrita (`publishing`, `playlists` write, `comments` write, `youtube_reporting_create_job`) está registrada no `mcp`, enquanto todas as tools de leitura continuam registradas.
  - Com `YOUTUBE_MCP_WRITE_GROUPS=playlists,comments`, apenas as tools de escrita desses 2 grupos são registradas.
  - Com `YOUTUBE_MCP_WRITE_GROUPS=all`, todas as 13 tools de escrita são registradas.
  - As funções Python subjacentes continuam importáveis diretamente pelos testes unitários existentes (`test_publishing.py`, `test_playlists.py`, `test_comments.py`, `test_reporting.py`).
- [x] Rodar `uv run --extra dev pytest tests/test_write_groups.py` e ver falhar.
- [x] Implementar helper `write_tool(group: str)` e função de registro isolável em `src/youtube_mcp/server.py` (permitindo recriar/testar o conjunto de tools registradas para diferentes valores de `YOUTUBE_MCP_WRITE_GROUPS` sem depender apenas do import time), e marcar as 13 tools de escrita nos módulos `publishing.py`, `playlists.py`, `comments.py` e `reporting.py` com `@write_tool("<grupo>")`.
- [x] Rodar `uv run --extra dev pytest` e `uv run --extra dev ruff check src tests`.
- [x] Commit: `feat: gate destructive tools behind YOUTUBE_MCP_WRITE_GROUPS`

### 3. Validação de escopo de escrita em runtime sem disparar OAuth

Arquivos:
- Alterar: `src/youtube_mcp/auth.py`
- Alterar: `src/youtube_mcp/server.py`
- Alterar: `tests/test_write_groups.py`

Passos:
- [x] Escrever testes em `tests/test_write_groups.py` verificando:
  - Quando `write_tool("publishing")` é executada e o token atual só possui `READONLY_SCOPES`, retorna `{"error": ...}` indicando o grupo/escopo ausente e NÃO chama `InstalledAppFlow`.
  - Quando o token possui os escopos exigidos pelo grupo, a tool executa normalmente.
- [x] Rodar `uv run --extra dev pytest tests/test_write_groups.py` e ver falhar.
- [x] Adicionar método `auth.require_write_group(group)` em `src/youtube_mcp/auth.py` (lançando `AuthError` se o token ativo não cobrir `WRITE_GROUP_SCOPES[group]`) e chamá-lo no wrapper de `write_tool(group)` em `src/youtube_mcp/server.py`.
- [x] Rodar `uv run --extra dev pytest` e `uv run --extra dev ruff check src tests`.
- [x] Commit: `feat: enforce per-token write scopes at runtime`

## Divergências
