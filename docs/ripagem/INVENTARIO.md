# Inventário do motor para a skill /ripagem

Base: Ripagem Maker 3.41.5 (`f2e91ad`, igual a `origin/main` em 21/12/2026). Todos os caminhos citados
no plano existem nesta versão. Nada do motor foi alterado no incremento 1: o executor importa e
reaproveita.

## Onde o estado mora hoje

| Item | Onde | Observação |
| --- | --- | --- |
| Demandas da esteira | `plataforma/workspace/esteira/*.json` (`esteira.load/save/update`) | Uma lista por máquina, travada por `threading.RLock`. |
| Projeto de troca | pasta do projeto + `trocas/plano.json` (`trocas.load/save`) | `plano.json` é a fonte de verdade das falas. |
| Fluxo automático | `automatico.path(out)` → estado do job | `run`, `submit`, `pause`, `resume_on_edit`, `retry_due`. |
| Jobs | `ml_core.submit/cancel_job`, `tarefas_ativas.json` | Retomados no início do app (`restore_interrupted_jobs`). |
| Pastas de trabalho | `armazenamento.current(kind)` | Por padrão **dentro do repositório** (`plataforma/workspace`, `saidas`). |
| Chaves | `credenciais`/`segredos` (chaveiro do sistema) | AssemblyAI, ElevenLabs e Gemini configuradas neste Mac; HeyGen não é provedor de `credenciais`. |
| Conta da equipe | `equipe_auth` + `supabase/` | Login e perfil via Supabase; migrações versionadas em `supabase/migrations`. |

## Mapa por área (contratos e efeitos)

| Área | Módulo | Entrada → saída | Efeitos em disco / rede | Uso pelo executor |
| --- | --- | --- | --- | --- |
| Demanda e estado | `esteira.py` (3368 l) | texto da task → demanda; `project_state(out)`, `act(card, ação)`, `apply_review(out, ação, corpo)`, `decide_delivery_audit(out, corpo)` | grava esteira/*.json, cria projetos, baixa vídeos | Incremento 2 (`iniciar demanda=`) |
| Rotas | `esteira_api.py` | HTTP `/api/esteira/*` no `app.py:8765` | aceita só pedidos locais (`diagnostico.local_request`) | não usado: o executor tem servidor próprio |
| Coordenação | `automatico.py` | `run(job, out)`: transcrição → falas → vozes → takes; `adapt_usage`, `_visual_read`, `ready_audio` | jobs em fila, chamadas pagas (voz) | referência de ordem e de erros transitórios |
| Menções | `mencoes.py` | palavras `{w,s,e}` + nomes → `(índice, tamanho, confiança)`; `timed_spans` não cruza frases/pausas | nenhum | **usado** (`pipeline.localizar`) |
| Cobertura | `conferencia_mencoes.py` | plano + transcrição → cobertura | bloqueia `export_xml` | incremento 2 |
| Forma e uso | `formas.py`, `gemini_formas.py` (Gemini, pago), `conferencia_uso.py`, `fichas.py` | sugestões revisáveis; nunca inventa dose | Gemini quando habilitado | incremento 3 |
| Ofertas | `ofertas.py`, `otimizacao.py`, `kits_otimizacao.py` | adaptação local de ofertas/kits | nenhum | incremento 5 |
| Imagem | `deteccao_visual.py` (OCR), `visual_referencia.py`, `visual_aparencia.py`, `visual_refino.py`, `falas_visuais.py`, `visuais.py` | quadros → candidatos de produto antigo; V2 por quantidade | cache de quadros, OCR local | incremento 2 (legenda gravada e potes na imagem) |
| Voz | `vozes.py` (ElevenLabs/MiniMax), `lote_vozes.py`, `perfil_voz.py`, `tratamento_audio.py` | texto + voz → áudio; conferência de timbre | chamadas pagas | incremento 3; hoje substituído por voz local simulada |
| Montagem | `montagem.py` (mapa de tempo com inserções), `trocas.py` (`preview_job`, `fast_delivery_job`, `export_xml`), `legendas.py`, `conferencia_final.py` | plano aprovado → XML/SRT/MP4 | escreve na pasta do projeto | `xmeml.py` **usado**; `export_xml` completo no incremento 2 |
| Gerador XML | `xmeml.py` | sequência, trilhas, clipes, arquivos, marcadores | nenhum | **usado** (`cortes.exportar_xml`) |
| Transcrição | `asr_worker.py` (mlx-whisper/faster-whisper), `asr_servico.py`, AssemblyAI em `app.py` | WAV 16 kHz → `{words:[{w,s,e,p}]}`; AssemblyAI traz speakers | local: nenhum custo | **usado** (`adaptadores.transcrever_local`) |
| Aprendizado | `ciclo_revisao.py`, `relatorio_ripagem.py`, `telemetria_relatorio.py` | decisões → relatório/telemetria | fila de sincronização remota | incremento 5–6 |
| Squad | `squad.py`, `squad_api.py`, `squad_fluxo.py` | tasks do Squad Ripagens | rede | incremento 2 |

## Contrato do executor (novo)

`plataforma/executor/` — ver docstrings. Resumo:

- `estado.py`: `estado.json` + `eventos.jsonl` por projeto em `RIPAGEM_EXECUTOR_DIR` (padrão
  `plataforma/workspace/executor`). IDs estáveis: projeto `rp-AAAAMMDD-xxxxxx`, revisão `r1`, pendência
  `p-<hash(fonte, tempo, trecho)>`. Toda gravação passa por `alterar(pid, fn, versao=)`, com trava entre
  processos e rejeição de versão antiga (`Conflito`). Tokens de revisão: só o hash, com prazo.
- `pipeline.py`: etapas entrada → transcrição → roteiro → voz → visual → legenda → montagem → prévia →
  revisão → render → auditoria,
  cada uma com chave (entrada + configuração + versão). Chave igual = reaproveita. Correção de texto
  invalida só a voz daquele trecho e o que deriva dela. Pausa/cancelamento entre etapas; erro registrado
  com a etapa; `execucao_exclusiva` impede dois coordenadores no mesmo projeto.
- `cortes.py`: lista única de cortes (V1 original, V2 pote, V3 legenda gravada, A1, A2) → prévia, MP4
  final e XML (xmeml).
  `conferir_xml` confere a contagem de clipes por faixa e se cada clipe aponta para a mídia certa.
- `adaptadores.py`: Whisper local (validado), voz `say` do macOS (simulada), cartão do pote (simulado,
  ou imagem de referência), ElevenLabs e Flow (pendentes).
- `render.py`: motor próprio em FFmpeg; segmentos com chave, hardware com volta ao software, camadas de
  imagem de canto ou de quadro inteiro ligadas no quadro exato.
- `legenda_gravada.py`: acha o bloco da legenda queimada com o produto antigo (RapidOCR, amostras numa
  chamada ao ffmpeg e busca binária nas bordas), mede o estilo (caixa, cores, raio, posição, entrelinha,
  fonte instalada mais parecida) e desenha o bloco novo em PNG do quadro inteiro. O nome novo completo
  é protegido (não conta como antigo).
- `srt.py`: legenda SRT com as trocas (download). `auditoria.py`: auditoria do MP4 final.
- `servidor.py` + `revisao.html`: tela de revisão em `127.0.0.1:8790/r/<projeto>#t=<token>`.
