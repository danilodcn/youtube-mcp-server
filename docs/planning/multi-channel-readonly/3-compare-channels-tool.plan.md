# Plano 3: Comparação de métricas entre canais (`youtube_compare_channels`)

Spec: [spec.md](./spec.md)

## Objetivo

Expor a tool MCP `youtube_compare_channels` para comparar métricas combinadas da YouTube Data API v3 e da YouTube Analytics API entre 2 ou mais canais configurados em uma única chamada, com cobertura completa de testes unitários.

## Pronto quando

- `uv run --extra dev pytest` verde (todos os testes originais + Planos 1, 2 e 3).
- `uv run --extra dev ruff check src tests` verde sem erros.

## Tarefas

### 1. Implementar `youtube_compare_channels` (Data API v3 + Analytics API)

Arquivos:
- Criar: `src/youtube_mcp/tools/compare.py`
- Alterar: `src/youtube_mcp/server.py`
- Criar: `tests/test_compare.py`

Passos:
- [x] Escrever testes em `tests/test_compare.py` cobrindo:
  - Menos de 2 canais informados retorna erro de validação sem chamar APIs.
  - 2+ canais válidos: para cada canal, ativa o respectivo `contextvar`, consulta Data API v3 (`channels.list(part="snippet,statistics", mine=True)`) e Analytics API (`reports.query` para o período), retornando métricas normalizadas lado a lado por canal.
  - `include_revenue=True` inclui `estimatedRevenue` na query da Analytics API; `include_revenue=False` (padrão) não solicita métricas monetárias.
  - Falha em um canal (ex.: token expirado ou erro de API) é isolada na entrada daquele canal (`error`), preservando os resultados dos demais canais.
  - `youtube_compare_channels` está registrada no servidor MCP mesmo em modo somente leitura.
- [x] Rodar o teste focado e observar falhas antes da implementação (`.venv/bin/pytest tests/test_compare.py`).
- [x] Implementar `youtube_compare_channels` em `src/youtube_mcp/tools/compare.py` e registrar o módulo em `src/youtube_mcp/server.py`.
- [x] Rodar testes focados (`.venv/bin/pytest tests/test_compare.py tests/test_channels.py`); o gate completo fica para o fim conforme instrução da execução.
- [x] Commit: `feat: add youtube_compare_channels tool for multi-channel metrics`

### 2. Documentar uso multi-canal e modo readonly no `README.md`

Arquivos:
- Alterar: `README.md`

Passos:
- [x] Documentar no `README.md`:
  - Fluxo CLI `youtube-studio-mcp login [--write-groups ...]`, `channels`, `logout`.
  - Modo somente leitura por padrão e variável `YOUTUBE_MCP_WRITE_GROUPS`.
  - Uso do parâmetro `channel` nas tools, `youtube_list_channels` e `youtube_compare_channels`.
  - Nota sobre adicionar todas as contas como *Test users* quando a tela de consentimento OAuth estiver em modo Testing.
- [x] Documentar o gate final: executado conforme os comandos de ambiente definidos na solicitação.
- [x] Commit: `docs: document multi-channel auth, readonly mode, and channel comparison`

## Divergências
