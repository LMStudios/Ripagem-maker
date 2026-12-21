# Incremento 1 · Inventário, prova curta e entrega em MP4

## Mudança de escopo (21/12/2026)

A entrega principal da skill passa a ser a **VSL editada, renderizada e auditada em MP4**, sem
Premiere. O XML FCP7 vira exportação opcional. Prévia, MP4 final e XML saem da mesma lista de cortes
(`cortes.montar`), e prévia e final usam o mesmo motor (`render.renderizar`, perfis `previa` e `final`).

Efeito no plano de incrementos:

| Incremento | Antes | Agora |
| --- | --- | --- |
| 1 | inventário + prova curta | + motor de render segmentado, auditoria do MP4, download e tela de entrega |
| 2 | VSL completa → XML | VSL completa → **MP4 auditado**; OCR do produto antigo na imagem (inclusive legenda gravada) entra na auditoria; XML pelo exportador existente fica opcional |
| 3–5 | uso, voz, cenas, caminhos | iguais; cada caso aceito por MP4 auditado |
| 6 | Premiere em Windows e Mac | aceite pelo MP4 (publicação) + XML opcional aberto no Premiere |

## O que funciona

Prova real com um recorte de 45 s da `FUNIL VSL 03 - GLYCORESET PRO.mp4` (2590–2635 s, uma fala:
"What if Glycor Set Pro doesn't work for me?"), trocando para o nome fictício "Demo Reset Max", em modo
de simulação (US$ 0, nenhuma chamada paga). Projeto `rp-20261221-804496`.

1. Pedido pela linha de comando (a skill chama a mesma linha). Cópia de trabalho do recorte somente
   leitura (o original não é tocado), proxy 540p sincronizado.
2. Whisper local (8 s) acha "Glycor Set Pro" (grafia aproximada, confiança 0,85, marcada para conferir).
3. Voz nova (local, simulada) encaixada no trecho; pote simulado em V2; lista única de cortes.
4. **Legenda gravada trocada no estilo da VSL original**: o OCR local (RapidOCR) acha o bloco
   "What if GlycoReset Pro / doesn't work for me." nos quadros 475–551 (exatos, nas duas bordas), mede
   caixa preta arredondada, cor do texto, posição, entrelinha e a fonte mais parecida entre as 836
   instaladas (Tahoma Bold 18), e desenha "What if Demo Reset Max / doesn't work for me." com a mesma
   quebra de linha, numa camada V3 que entra e sai no mesmo quadro da original. ~8 s por menção.
5. Prévia pelo motor de render (perfil `previa`). Re-transcrição do trecho: "What if demo reset max…".
6. Tela de revisão no celular e no computador: assistir (montagem e vídeo final), comparar antes e
   depois, fila de pendências, corrigir trecho, aprovar e renderizar, auditoria, baixar vídeo e legenda.
   O cartão do trecho mostra a legenda na tela antes e depois; a linha do tempo ganhou a faixa V3.
   Sem token: 401. Versão antiga numa decisão: recusada com mensagem clara.
7. **Vídeo final**: 404x720, 30000/1001 fps, 45,01 s (iguais ao original), H.264 por hardware
   (VideoToolbox), AAC estéreo 256k, legenda gravada na imagem (sem faixa solta; o SRT fica para
   download). Render de 45 s em ~4 s; auditoria em ~15 s.
8. **Correção de um trecho** depois do render: só voz, mixagem e união refeitas; os 4 segmentos de vídeo
   foram reaproveitados (0 renderizados), auditoria aprovada de novo. Corrigir o texto refaz também a
   legenda gravada daquele trecho.
9. **Auditoria** do MP4: formato, sincronia áudio/vídeo (0,1 ms), quadros pretos novos, pico de áudio,
   silêncio novo junto a cortes, quadro idêntico ao original nos limites (PSNR), produto antigo ainda
   audível e troca reconhecida (Whisper local sobre o MP4), SRT sem o produto antigo, **OCR do MP4 perto
   de cada troca** (nenhum texto com o produto antigo; bloco novo presente no primeiro e no último quadro
   e ausente no quadro antes e depois). O que não foi verificado é listado. Na prova ela acusou, com
   razão, o frasco com rótulo "GLYCO RESET PRO" em 0:20 (cena sem fala do produto): troca visual de pote,
   que ainda não existe.
10. XML opcional da mesma lista: V1 1, V2 1, V3 1, A1 2, A2 1 clipes, cada um apontando para a mídia certa.

## Como repetir

```bash
python3 -m plataforma.executor diagnostico
python3 -m plataforma.executor iniciar --video "<VSL>.mp4" --antigo "Glycoreset Pro" --novo "Demo Reset Max" --inicio 2590 --fim 2635
python3 -m plataforma.executor servir --porta 8790        # em outro terminal
python3 -m plataforma.executor revisar                    # imprime o link da tela
python3 -m plataforma.executor renderizar                 # ou "Aprovar e renderizar" na tela
python3 -m plataforma.executor exportar                   # XML opcional
```

Testes (mídia sintética, sem rede): `python -m pytest tests/test_executor.py` → 16 passaram em ~50 s.
Cobrem: nome novo protegido e antigo isolado visível, conflito de versão, token por projeto com prazo,
prévia, XML, correção refazendo só o afetado, manter original, entrega com pendências exigindo
confirmação, vídeo final com formato preservado e auditoria aprovada, segmentos reaproveitados após
correção, render interrompido retomando do segmento, hardware recusado caindo para software, auditoria
acusando produto antigo audível (e aceite só com motivo), download protegido, e legenda gravada trocada
(vídeo sintético com duas legendas queimadas: a do nome novo fica intacta, a do antigo é refeita nos
quadros 102–149 exatos, conferida por OCR no MP4 e no XML). O OCR roda só nesse teste.
O ambiente deste Mac não tinha pytest; foi usado um venv temporário com `--system-site-packages`.

## Motor de render

- Vídeo em segmentos (bordas das camadas de vídeo e no máximo 20 s). Chave por segmento: perfil,
  codificador, fonte, quadros e camadas que o tocam. Segmento igual é reaproveitado; cada um é gravado
  num temporário e renomeado ao terminar, então uma queda recomeça do segmento seguinte.
- Áudio mixado inteiro (A1 original + A2 vozes) e unido ao vídeo sem recodificar.
- Hardware: VideoToolbox no Mac, NVENC no Windows quando a placa grava de fato; se o hardware recusar,
  refaz no libx264 (`RIPAGEM_RENDER_HW=0` força o software). Final em bitrate alvo acima do original.
- Pausa e cancelamento entre segmentos; retomar continua o render pedido.

## Dependências externas

| Dependência | Status | Detalhe |
| --- | --- | --- |
| FFmpeg / render final | validada | recorte, proxy, segmentos, VideoToolbox, auditoria |
| Transcrição local (mlx-whisper) | validada | sem speakers; também usada na auditoria da fala |
| Speakers (diarização) | pendente | AssemblyAI (pago, chave presente) ou importação |
| ElevenLabs | pendente | chave presente; não chamada (modo de simulação) |
| Voz local (`say`) | simulada | só para a prova; nunca para publicação; não existe no Windows |
| Pote novo | simulada | cartão local; com `--referencia` usa a imagem aprovada |
| Google Flow | pendente | sem API oficial (ver abaixo) |
| Legenda gravada (RapidOCR local) | validada | lê, mede o estilo e refaz o bloco; sem RapidOCR a etapa fica pendente e avisa |
| OCR do produto antigo na imagem | pendente | já confere o texto perto de cada troca; varrer o vídeo inteiro (`deteccao_visual.py`) no incremento 2 |
| Acesso remoto autenticado | pendente | servidor só em 127.0.0.1; decisão necessária (ver abaixo) |

### Google Flow

Em 21/12/2026 não há API oficial do Flow: ele é uma ferramenta web em labs.google, liberada por plano
do Google AI/Workspace. A via oficial programável para o mesmo modelo é o Veo pela API Gemini, que é
outro provedor e exige escolha. Existe um serviço não oficial (useapi.net) que opera a conta do Flow do
usuário; os termos do Google para isso não estão claros. Sem decisão, o adaptador fica pendente e a
alternativa é a fila assistida (referências prontas + prompt copiável + importação na cena).

### Acesso de outro dispositivo

O servidor de revisão escuta só em 127.0.0.1. Nesta máquina não há `cloudflared`, `tailscale` nem
`ngrok`. Opções, todas com conexão iniciada pelo executor:

1. **Relé pelo Supabase já usado pelo app** (recomendado a médio prazo): login da equipe, acesso por
   projeto/equipe, proxies e MP4 final em Storage privado com URL temporária, decisões numa tabela que
   o executor lê. Exige migração revisável no projeto Ripagem Maker.
2. **Túnel Cloudflare** com Cloudflare Access: rápido para validar no celular; exige `cloudflared` e conta.
3. **Tailscale**: celular e Mac na mesma rede privada; exige instalar nos dois aparelhos.

## Limites conhecidos (o vídeo ainda não é "pronto para publicação")

- **Potes e rótulos antigos** na imagem continuam no MP4 (ex.: frasco "GLYCO RESET PRO" em 0:20). A
  auditoria acusa os que aparecem perto das trocas; a varredura do vídeo inteiro entra no incremento 2 e
  a correção da imagem depende de cenas geradas (Flow) ou composição com a arte oficial (incremento 4).
- Legenda gravada: só blocos de texto em linhas (caixa ou texto solto). Legenda animada palavra a palavra,
  com destaque colorido por palavra ou com contorno grosso ainda não é reproduzida; nesses casos a
  auditoria acusa e o trecho volta para revisão. Fonte: a mais parecida entre as instaladas; se a fonte
  da VSL não estiver no computador, o desenho fica próximo, não idêntico.
- Voz e pote são simulados; a publicação exige ElevenLabs e a arte aprovada do pote.
- A sequência não expande: a voz nova é encaixada no tempo do trecho; se não couber, vira aviso.
- Sem transições ou B-roll ainda: a estrutura de cortes aceita faixas V2+ (o render sobrepõe qualquer
  camada de imagem, de canto ou de quadro inteiro); cada tipo entra com o caso que o exige.
- Demanda do Squad, modo de uso, ofertas e speakers ainda não passam pelo executor.

## Próximo incremento (2)

VSL completa local → menções com `conferencia_mencoes` → leitura visual com `deteccao_visual` (OCR de
rótulo e legenda gravada) usada na revisão e na auditoria do MP4 → MP4 final auditado; XML opcional
pelo `trocas.export_xml`. Reproduzir o caso das 23 pendências da Glycoreset Pro numa cópia; a regra
"Glycoreset Pro passa, Glycoreset isolado continua visível" já está coberta por teste.

## Como reverter

Os arquivos são todos novos (nenhum módulo do motor mudou). Para reverter: `git revert` do commit, ou
apagar `plataforma/executor/`, `.claude/skills/ripagem/`, `docs/ripagem/`, `tests/test_executor.py` e as
linhas correspondentes do `.gitignore`. Os projetos de teste ficam em `plataforma/workspace/executor/`
(fora do Git) e podem ser apagados.
