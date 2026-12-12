# Spec: Multi-canal e modo somente leitura por padrão

## Contexto

Este fork do `youtube-mcp-server` atualmente opera com um único `token.json` global em `~/.youtube-mcp/`, solicita todos os escopos OAuth de escrita/upload/delete por padrão e registra todas as tools destrutivas no servidor MCP.

Precisamos consultar e comparar métricas (YouTube Data API v3 + Analytics API) de 2 ou mais canais administrados em uma única instância do servidor MCP, com modo somente leitura por padrão e escrita habilitável de forma opcional e granular (tanto no servidor quanto por canal).

A arquitetura multi-canal adotará como base o desenho do [PR #19](https://github.com/pauling-ai/youtube-mcp-server/pull/19) (`accounts.py` + wrapper com `contextvar` no `server.py` + subcomandos CLI `login`, `channels` e `logout`), estendido com controle de modo somente leitura/escrita opcional, tool MCP `youtube_list_channels` e tool de comparação `youtube_compare_channels`.

## Escopo

1. **Modo somente leitura por padrão com escrita opcional (híbrido):**
   - Escopos OAuth padrão (readonly — observação: `youtube.force-ssl` concede permissão ampla na tela de consentimento do Google, mas é mantido para `youtube_list_comments` não retornar HTTP 403; a proteção de somente leitura por padrão é garantida no nível do servidor MCP ao não registrar tools de escrita):
     - `https://www.googleapis.com/auth/youtube.readonly`
     - `https://www.googleapis.com/auth/youtube.force-ssl` (mantido para garantir `youtube_list_comments` sem HTTP 403)
     - `https://www.googleapis.com/auth/yt-analytics.readonly`
     - `https://www.googleapis.com/auth/yt-analytics-monetary.readonly`
   - Escopos OAuth de escrita (opcionais, adicionados conforme grupos habilitados):
     - `https://www.googleapis.com/auth/youtube` (grupos `playlists`, `comments`, `publishing`)
     - `https://www.googleapis.com/auth/youtube.upload` (grupo `publishing`)
     - Grupo `reporting` mapeia para lista vazia `[]` de escopos extras (a Reporting API usa `yt-analytics*.readonly`), mas permanece protegido pelo gate `YOUTUBE_MCP_WRITE_GROUPS`.
   - Variável de ambiente `YOUTUBE_MCP_WRITE_GROUPS` (padrão vazio = somente leitura):
     - Quando vazia/ausente, nenhuma tool de escrita/destrutiva é registrada no MCP.
     - Aceita lista separada por vírgulas dos grupos `publishing`, `playlists`, `comments`, `reporting` ou o valor `all`.
     - Mapeamento de tools de escrita por grupo:
       - `publishing`: `youtube_upload_video`, `youtube_update_video`, `youtube_set_thumbnail`, `youtube_delete_video`
       - `playlists`: `youtube_create_playlist`, `youtube_update_playlist`, `youtube_delete_playlist`, `youtube_add_to_playlist`, `youtube_remove_from_playlist`
       - `comments`: `youtube_post_comment`, `youtube_reply_to_comment`, `youtube_delete_comment`
       - `reporting`: `youtube_reporting_create_job`
   - Seleção de permissões por canal no login:
     - `youtube-studio-mcp login [--write-groups <grupos|all>]` solicita apenas os escopos readonly por padrão, ou adiciona os escopos dos grupos escolhidos para aquele canal.
     - Em runtime, chamar uma tool de escrita em um canal cujo token não possui os escopos necessários retorna erro claro informando qual permissão falta, sem abrir navegador.

2. **Suporte nativo a múltiplos canais em uma única instância MCP:**
   - Armazenamento por canal em `~/.youtube-mcp/channels/<channel_id>/` (token + metadados `channel_id`, `title`, `handle`), compartilhando `client_secret.json`.
   - Subcomandos CLI:
     - `youtube-studio-mcp login [--write-groups ...]`
     - `youtube-studio-mcp channels`
     - `youtube-studio-mcp logout <channel>`
   - Wrapper no `server.py` usando `contextvar` para injetar o parâmetro opcional `channel: str | None = None` em todas as tools autenticadas (aceitando `@handle`, título ou `channel_id`), e incluir `signed_in_as` nas respostas.
   - Resolução do canal:
     - Com 1 único canal configurado e `channel` omitido, usa esse canal.
     - Com 2+ canais configurados e `channel` omitido, recusa executar e retorna erro listando os canais disponíveis (não adivinha).
   - Robustez para MCP stdio:
     - Chamadas de tool nunca abrem navegador quando um token de canal expira/falha; retornam erro orientando rodar `login`.
     - Output de OAuth vai para `stderr` e servidor local de consentimento tem timeout de 5 minutos.
   - Retrocompatibilidade e tools de auth existentes:
     - Se existir `~/.youtube-mcp/token.json` legado e nenhum canal em `channels/`, continua funcionando como fallback de leitura (sem migração automática).
     - `youtube_auth()` não abre navegador em modo multi-canal; retorna instrução para rodar `youtube-studio-mcp login`.
     - `youtube_auth_status()` retorna resumo dos canais configurados (ou do `token.json` legado se `channels/` estiver vazio) + status de cota.
   - Tool MCP `youtube_list_channels`: retorna localmente (sem gastar cota da API) a lista de canais configurados com `channel_id`, `title`, `handle`, status do token (`valid`/`expired`) e escopos/grupos de escrita concedidos.

3. **Comparação de métricas entre canais:**
   - Tool MCP `youtube_compare_channels(channels: list[str], start_date: str | None = None, end_date: str | None = None, include_revenue: bool = False)`:
     - Exige pelo menos 2 canais (resolvidos por `@handle`, título ou `channel_id`).
     - Para cada canal, consulta Data API v3 (`channels.list` com `mine=True` -> inscritos, views totais, contagem de vídeos) e Analytics API (`reports.query` no período -> views, estimatedMinutesWatched, averageViewDuration, subscribersGained, subscribersLost, e opcionalmente estimatedRevenue se `include_revenue=True`).
     - Retorna estrutura normalizada por canal lado a lado, isolando erros parciais por canal sem derrubar a resposta inteira quando possível.

4. **Qualidade e testes:**
   - Manter todos os 100 testes existentes passando.
   - Cobrir com testes unitários: escopos readonly vs write groups, registro condicional de tools no servidor, bloqueio em runtime por falta de escopo no canal, armazenamento/resolução/migração multi-canal, CLI `login`/`channels`/`logout`, `youtube_list_channels` e `youtube_compare_channels`.

## Fora do escopo

- Alterar o transporte MCP (continua stdio via FastMCP).
- Migrar `mcp` para a versão 2.x.
- Criar interface web ou dashboard visual para comparação.
- Implementar `youtube_compare_top_videos` ou comparação vídeo-a-vídeo (pode ser feito combinando `youtube_analytics_top_videos(channel=...)`).
- Publicação de nova versão no PyPI (`publish.sh`).

## Regras verificáveis

1. `YOUTUBE_MCP_WRITE_GROUPS` ausente ou vazia ⇒ nenhuma das 13 tools de escrita listadas no Escopo está registrada no `mcp`.
2. `YOUTUBE_MCP_WRITE_GROUPS=playlists,comments` ⇒ apenas tools de `playlists` e `comments` são registradas; `publishing` e `reporting` permanecem ausentes.
3. `YOUTUBE_MCP_WRITE_GROUPS=all` ⇒ todas as 13 tools de escrita são registradas.
4. `SCOPES` padrão (sem `write_groups`) não contém `youtube` nem `youtube.upload`; contém exatamente `youtube.readonly`, `youtube.force-ssl`, `yt-analytics.readonly`, `yt-analytics-monetary.readonly`.
5. Chamar uma tool de escrita com token de canal que só tem escopos readonly retorna erro explícito sem disparar `InstalledAppFlow`.
6. Com 2+ canais em `channels/` e `channel=None`, qualquer tool autenticada retorna erro listando os canais disponíveis.
7. `youtube_list_channels()` não faz chamadas HTTP às APIs do Google e lista todos os canais em `channels/`.
8. `youtube_compare_channels(channels=[...])` rejeita menos de 2 canais e, para 2+ canais válidos, consulta Data API v3 e Analytics API usando as credenciais de cada canal isoladamente (via `contextvar`).

## Critérios de aceitação

- [ ] Suite completa de testes passa (`uv run --extra dev pytest`) com todos os 100 testes originais + novos testes unitários verdes.
- [ ] Lint passa sem erros (`uv run --extra dev ruff check src tests`).
- [ ] Em modo padrão (`YOUTUBE_MCP_WRITE_GROUPS` não definida), apenas tools de leitura, auth, `youtube_list_channels` e `youtube_compare_channels` estão registradas no servidor MCP.
- [ ] Com `YOUTUBE_MCP_WRITE_GROUPS` definida, apenas os grupos configurados têm suas tools registradas e o runtime valida escopos do token do canal antes de executar escrita.
- [ ] Múltiplos canais podem ser autenticados via `youtube-studio-mcp login`, listados via CLI (`channels`) e via MCP (`youtube_list_channels`), removidos via `logout` e selecionados por chamada via parâmetro `channel`.
- [ ] `youtube_compare_channels` retorna métricas combinadas de Data API v3 e Analytics API para 2+ canais em uma única chamada.

## Planos

| # | Plano | Escopo | Status |
| --- | --- | --- | --- |
| 1 | [1-readonly-and-write-groups.plan.md](./1-readonly-and-write-groups.plan.md) | Escopos OAuth readonly por padrão, `YOUTUBE_MCP_WRITE_GROUPS`, registro condicional de tools de escrita e validação de escopo em runtime | a implementar |
| 2 | [2-multi-channel-auth-and-cli.plan.md](./2-multi-channel-auth-and-cli.plan.md) | `accounts.py`, armazenamento por canal, CLI `login`/`channels`/`logout`, wrapper com `contextvar` no `server.py` e tool `youtube_list_channels` | a implementar |
| 3 | [3-compare-channels-tool.plan.md](./3-compare-channels-tool.plan.md) | Tool `youtube_compare_channels` (Data API v3 + Analytics API lado a lado) e testes unitários de integração multi-canal | a implementar |
