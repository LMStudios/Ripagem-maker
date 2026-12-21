---
name: ripagem
description: Entrega uma VSL com o produto trocado, renderizada e auditada em MP4, pelo executor local do Ripagem Maker, com link privado de revisão. Use quando o editor pedir /ripagem iniciar|status|revisar|retomar|renderizar|exportar, ou disser em linguagem natural algo como "pegue a VSL 03 e troque para Glycoreset Pro", "como está o projeto rp-…", "me manda o link de revisão", "renderiza", "baixar o vídeo final", "salva o XML".
---

# /ripagem

Objetivo: o editor envia a VSL original e recebe um **MP4 final** adaptado, revisado e auditado,
sem abrir o Premiere. O XML para o Premiere é opcional. Prévia, MP4 e XML saem da mesma lista de cortes.

O executor roda no computador que tem as mídias (este repositório). Você só envia comandos e lê o
estado; a lógica está em `plataforma/executor/` (testada em `tests/test_executor.py`). Não duplique
regras aqui: se algo precisa mudar, mude o código.

Rode tudo a partir da raiz do repositório:

    python3 -m plataforma.executor <comando> [--json]

## Comandos

| Pedido | Comando |
| --- | --- |
| diagnóstico | `diagnostico` |
| iniciar | `iniciar --video "<arquivo>" --antigo "<produto antigo>" --novo "<produto novo>" [--inicio S --fim S] [--transcricao json] [--referencia pote.png]` |
| status | `status --projeto rp-…` (sem `--projeto`: o mais recente) |
| revisar | `revisar --projeto rp-… [--horas 24]` → link `…/r/rp-…#t=…` |
| retomar | `retomar --projeto rp-…` (continua da última etapa válida; retoma render pausado) |
| decidir | `decidir --projeto rp-… --pendencia p-… --acao aprovar|corrigir|manter_original|reabrir --versao N [--texto …]` |
| renderizar (entrega) | `renderizar --projeto rp-…` ou `--com-pendencias --confirmo` → MP4 final (legenda gravada já trocada no estilo da original) + SRT + auditoria |
| aceitar auditoria | `aceitar-auditoria --projeto rp-… --versao N --motivo "…"` (só com motivo) |
| XML opcional | `exportar --projeto rp-…` |
| pausar / cancelar | `pausar --projeto rp-…` / `cancelar --projeto rp-…` |
| servidor da revisão | `servir --porta 8790` (deixe rodando em segundo plano) |

## Como responder

Toda resposta ao editor traz, nesta ordem: projeto, estado, etapa, contagem concluída, pendências,
próxima ação e link de revisão quando houver. Depois do render, diga o resultado da auditoria
(aprovada ou alertas, com os tempos) e o que ficou "não verificado". Use a saída do comando (`--json`
para ler campos), sem inventar números.

Estados: `aguardando_revisao` → `pronto_para_render` → `renderizando` → `entregue` ou
`alertas_auditoria` (corrigir o trecho ou aceitar com motivo).

## Linguagem natural

1. Ache a VSL: procure o arquivo pelo nome dito (ex.: `mdfind -name "VSL 03"` ou a pasta de VSLs
   configurada no app). Se houver duas com o mesmo nome, mostre as duas e peça a escolha.
2. Antes de iniciar, mostre origem, destino, produto antigo e novo, duração e previsão de custo
   (nesta versão: US$ 0, modo de simulação). Pergunte de uma vez só o que faltar ou conflitar.
3. Nunca invente preço, dose, via de uso, frequência, eficácia ou prazo. Mudança de modo de uso
   fica fora desta versão: avise e não prossiga com ela.
4. Demanda do Squad (`demanda=123`): ainda não implementado no executor. Diga isso e peça o vídeo e
   os nomes dos produtos.
5. Não chame o vídeo de "pronto para publicação" se a auditoria tiver alertas não aceitos ou se a voz
   ou o pote ainda forem simulados (o estado mostra `simulacao` e as dependências).

## Revisão remota

`revisar` gera um link que vale só para aquele projeto e pelo prazo pedido. Na tela: assistir,
comparar antes e depois, revisar pendências, corrigir trecho, aprovar e renderizar, baixar o vídeo
final e a legenda. O servidor escuta em 127.0.0.1; de outro dispositivo, só por um túnel iniciado pelo
executor (ainda não configurado: ver `docs/ripagem/INCREMENTO-1.md`). Nunca exponha a porta
diretamente nem cole o token em lugares públicos.

## Diagnóstico e retomada

- `diagnostico` lista FFmpeg, codificador por hardware, Whisper local, voz local, chaves configuradas
  (só sim/não) e o status de cada dependência externa: validada, simulada ou pendente.
- Estado `erro`: leia `status --json` → `erros`, corrija a causa e rode `retomar` ou `renderizar`;
  os segmentos já gravados são reaproveitados.
- Projeto parado em outro computador: copie a pasta `plataforma/workspace/executor/projetos/rp-…`
  com as mídias; `retomar` reaproveita tudo o que tiver a mesma entrada.
