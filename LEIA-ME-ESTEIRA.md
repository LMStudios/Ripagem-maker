# Esteira de produção (VSL / Demandas)

A partir da versão 3.28.0, o Ripagem Maker abre em **VSL / Demandas**. O editor clica na demanda e o app faz o resto até a entrega. O editor só age quando uma decisão é realmente dele.

## Navegação

O menu principal tem três seções.

| Seção | O que reúne |
|---|---|
| **VSL / Demandas** | Demandas do squad, VSLs em processamento, revisões, pendências, concluídas e histórico. Projetos antigos aparecem aqui também. |
| **Ajustes** | Automação e demandas (nova aba), integrações e chaves, fluxo e notificações, takes e áudio, pastas, versão. Experiência Studio e Equipe (administradores) ficam aqui. |
| **Ferramentas avulsas** | Transcrição, menções, adaptação, falas, limpeza e separação de áudio, takes, B-rolls, SRT, XML, Microlead’s, Nomenclatura VTurb e troca de potes manual, com busca. |

Projetos, Microlead’s, Nomenclatura, Experiência Studio e Equipe continuam existindo, mas fora da navegação principal. A paleta de busca (Ctrl/⌘ K) foi removida porque era um segundo modo de navegação.

## Tela inicial: Hoje

A tela inicial responde só "o que eu faço hoje?". O topo mostra a data, quantas VSLs precisam do editor e uma linha por VSL do dia, com o prazo ("Entrega hoje", "Atrasada · era ontem"), o produto, uma frase do que fazer e **um** botão:

| Situação | Frase | Botão |
|---|---|---|
| Nova | Clique em Começar. O app baixa a VSL e faz o resto sozinho. | **Começar** |
| Precisa de você / para revisar | O que falta, dito pelo app | **Resolver** |
| Com erro | O motivo | **Ver o problema** |
| Processando | Nada para você agora, com o andamento | nenhum |
| Pronta hoje | Abra para baixar o XML e a legenda | **Ver entrega** |

Entram em "Hoje": o que precisa do editor, o que entrega hoje ou está atrasado, o que está em processamento, a demanda colada ou recebida hoje sem prazo e o que ficou pronto com entrega hoje. A ordem é: o que espera o editor, o que começa com um clique, o que o app está fazendo e, por último, o que está pronto. Sem nada para hoje, a tela sugere a próxima entrega para adiantar.

O restante, com a busca, fica recolhido em **Todas as demandas**. Colar uma task continua em **+ Colar demanda**.

O prazo é lido de `Prazo`, `Entrega`, `Data de entrega`, `Data limite`, `Vencimento` ou `Due date`, nos formatos `12/12`, `12/12/2026`, `2026-12-12`, `12 de dezembro`, `hoje` e `amanhã`.

## Como uma demanda chega

1. **Colada**: em VSL / Demandas, use **+ Colar demanda** e cole a task do squad. Ela começa na hora.
2. **Pasta compartilhada**: em Ajustes → Automação, indique a pasta onde o squad deixa as tasks em `.txt`, `.md` ou `.json`. Cada arquivo vira uma demanda. Se o editor corrigir um campo, a correção vale mesmo que o arquivo mude.
3. **Endereço JSON (opcional)**: uma URL que devolve uma lista de tasks, ou `{"demandas": [...]}`.

O botão Demandas do Squad na tela inicial abre a integração com a conta do editor. A esteira aceita texto, pasta ou endereço JSON.

Com a lista de VSL / Demandas aberta, toda task que **chega** pela pasta ou pelo endereço começa sozinha, sem clique: o app lê o produto novo, baixa a VSL do link e transcreve. Para não gastar créditos de uma vez:

- o que já estava na pasta (ou no endereço) na primeira leitura é histórico e só começa com um clique, exceto o que entrega entre ontem e amanhã, que começa sozinho (o prazo mais próximo primeiro);
- inicia uma demanda nova por vez, e só quando há menos de três baixando ou transcrevendo;
- o início automático usa a sessão da equipe, como o clique do editor; sem sessão ativa, a demanda espera;
- com "Começar a processar assim que a demanda for aberta" desligado em Ajustes, nada começa sozinho.

O código atual não tinha integração com a ferramenta de tasks do squad. As três entradas acima funcionam sem depender dela. Para ler as tasks direto da ferramenta usada pelo squad, é preciso saber qual é e como ela autentica.

### Campos lidos da task

Rótulos com dois-pontos, sem diferença entre maiúsculas e acentos. Exemplo:

```
VSL 12 - Emagrecimento lead nova
Squad: Ripagem 2
ID: RIP-482
Produto antigo: Glucoshield
Produto novo: Glycowise
Link da VSL: https://drive.google.com/file/d/…/view
Arquivo: /Volumes/VSLs/RIP-482.mp4
Modo de uso: cápsulas para gotas
Oferta: 2/3/6 para 1/3/6 ($59/$39/$29 - $59/$117/$174)
Prazo: 12/12/2026
Obs: manter a trilha original
```

- `Produto:` sem qualificação é tratado como produto novo. `Produto: Glucoshield -> Glycowise` (ou `para`) preenche o antigo e o novo.
- Sem rótulo de link da VSL, o app escolhe entre os links da task o que é de vídeo (arquivo do Drive, `.mp4`, `.m3u8`, Dropbox, Vimeo, player de vídeo). Pasta do Drive nunca é usada como vídeo.
- O título é a primeira linha sem rótulo.
- O código da demanda também é reconhecido no formato `#123` ou `ABC-123`.
- O modo de uso só vira troca de forma quando as duas formas são inequívocas.
- Texto livre sem rótulos também é lido: "projeto da Golden Brain", "trocar Neurotonix por Golden Brain", "Neurotonix -> Golden Brain" e "VSL da Neurotonix para a Golden Brain". "VSL da X" sozinho não vira produto novo, porque costuma ser a VSL de origem.
- Sem produto novo, o app sugere um que já conhece (subpasta da pasta de takes ou produto de outra demanda) se exatamente um deles aparece no texto. O editor confirma com **Continuar**; enquanto isso a VSL já baixa.
- O que não está escrito fica vazio. O app não inventa nada.

## O que acontece no clique

1. Lê a demanda e confere o indispensável. Só o produto novo é obrigatório, ou a oferta quando a demanda é somente de preços. Se faltar, o app pede apenas esse campo.
2. Confere a autorização de consumo e os limites. Com "Autorizo… em todas as demandas" ligado em Ajustes, não pergunta. Desligado, mostra **Autorizar e iniciar**, mas o download da VSL já começa, porque baixar não gasta créditos. Se o editor autorizar durante o download, a transcrição começa sozinha quando o download termina.
3. Localiza o vídeo nesta ordem:
   1. o arquivo indicado na task;
   2. um arquivo da pasta de VSLs com o código ou o título da demanda no nome;
   3. o download pelo link da VSL: Drive, link direto, HLS e Dropbox. Se o link abrir uma página de player, o app tenta achar o vídeo nela (yt-dlp). Se não conseguir, pede o arquivo.

   Sem nenhum deles, mostra **Selecionar vídeo da VSL**.
4. Copia ou baixa o vídeo numa fila própria. O original do editor não é movido.
5. Inicia a mesma transcrição do fluxo manual pelo AssemblyAI, com o modo automático já configurado:
   - produto antigo da task, ou identificação automática;
   - produto novo;
   - oferta;
   - troca de forma;
   - vozes padrão por speaker;
   - pasta de takes do produto.
6. O modo automático encadeia identificação, adaptação e validação dos textos, geração de falas, takes, legenda e XML. Se encontrar algo que precisa de decisão humana, ele pausa e mostra a decisão no centro da tela da VSL, **um trecho por vez**:
   - **menções com grafia parecida**: o trecho com a palavra marcada, como fica se trocar, o áudio do trecho e duas opções, "É o produto · trocar" ou "Não é · manter";
   - **quem fala** (speaker a confirmar): o trecho, o áudio, o palpite do app e um botão por speaker, com as amostras de cada um para comparar;
   - **áudio com alerta**: a fala nova, o alerta, o áudio e as opções "Está certo" ou "É o speaker X". Escolher outro speaker descarta a fala e o app gera de novo com a voz certa;
   - **voz de um speaker**: a amostra de quem fala e o campo do ID da voz, com "Usar nas próximas VSLs" (grava em Ajustes).

   Na revisão trecho a trecho, o topo mostra "Trecho X de N", quantos já foram respondidos e um ponto por trecho. Escolher uma opção já leva ao próximo trecho sem resposta. **← Anterior** e **Próximo →** (ou as setas do teclado) permitem ir e voltar; as escolhas ficam guardadas mesmo quando a tela se atualiza. Um único botão, **Confirmar e continuar**, grava as decisões com as mesmas regras do estúdio e o app continua sozinho. Se faltar algum trecho, a tela vai até ele. As demais pendências (legenda) abrem o estúdio direto na etapa. Ao voltar pelo link **← Voltar para a VSL**, o app continua sozinho.

### Takes sem gargalo

A etapa de takes não para para perguntar:

- **busca do produto antigo na imagem**: se o estúdio já tiver aberto uma busca, a esteira espera ela terminar. Toda aparição provável que a fala não cobre recebe um take e fica registrada como aprovação automática no relatório. Cobrir a mais só põe um take; deixar de cobrir mostraria o produto antigo;
- **fala com quantidade** ("6 potes"): usa os takes do kit falado, sem repetir o mesmo take em sequência;
- **fala sem quantidade** ou com nome de produto: usa os takes **UGC** da pasta, sorteados para variar. Sem UGC, usa takes de produto de qualquer quantidade;
- **quantidade sem take na pasta** (por exemplo, a fala cita 6 potes e não há take de 6): usa takes sem quantidade (UGC, esteira ou estoque), variando, e anota a troca no relatório;
- **nada na pasta que cubra o trecho**: o trecho vira um marcador "revisar no Premiere" no XML e no relatório, e a montagem segue.

Seta (gráfico) nunca cobre uma fala. A troca de potes manual e o preenchimento aleatório autorizado continuam no estúdio para quem quiser ajustar.

A pasta de takes é procurada como uma subpasta da pasta raiz de takes com o nome do produto novo. Produto ainda sem pasta própria usa a pasta de UGC/genéricos da raiz (`UGC`, `Takes UGC`, `Genéricos`, `Geral`, `Apoio` ou `Depoimentos`), se houver uma só. Sem correspondência única, o projeto anda até os takes e pede só a pasta.

## Tela da VSL

O centro da tela mostra só o que o editor precisa verificar. Na maioria dos estados há **um** botão; nunca mais de dois. Não existe botão para algo que o app pode fazer sozinho (por exemplo, "retomar depois de revisar").

**Mais ferramentas** fica escondido. Aparece só para quem ligar "Mostrar Mais ferramentas na tela da VSL" em Ajustes → Automação. As mesmas ferramentas também estão em Ferramentas avulsas, com busca. Quando ligado, reúne:

- estúdio completo;
- pasta do projeto;
- dados da demanda;
- pausar ou retomar a automação;
- outro vídeo;
- arquivos da entrega;
- arquivar.

O andamento é calculado pelos arquivos salvos no projeto. Nenhuma etapa é marcada como concluída sem um arquivo que comprove:

1. vídeo;
2. transcrição;
3. produto antigo;
4. produto novo;
5. speakers;
6. menções;
7. textos;
8. falas;
9. takes;
10. XML e legenda.

## Ajuda ao passar o mouse

Botões, campos, etapas do andamento, cards da lista, seções do menu e campos de Ajustes explicam, num balão, o que fazem ou o que falta fazer. O balão aparece ao passar o mouse e também no foco do teclado (Tab). No estúdio, as etapas, o botão principal e os botões fixos do topo também têm ajuda. O código fica em `plataforma/static/ajuda.js`: basta pôr `data-ajuda="texto"` num elemento.

## Arquivos

- `plataforma/esteira.py`: leitura das tasks, estado, início e retomada.
- `plataforma/esteira_api.py`: rotas `/api/esteira…`.
- `plataforma/static/esteira.js` e `plataforma/static/esteira.css`: telas VSL / Demandas, VSL e Ajustes → Automação.
- `plataforma/workspace/esteira/`: demandas recebidas, consumo do mês e vídeos enviados pela tela. Fica fora do Git.

Ajustes da automação ficam em `plataforma/workspace/ajustes.json`, chave `esteira`. As chaves de API continuam no cofre do sistema, em Integrações.

## Mapeamento do código antes da mudança

| Área | Onde estava | Observação |
|---|---|---|
| Servidor | `app.py` (transcrição AssemblyAI, fatiamento, `/upload`, rotas da troca de potes) e `plataforma/api.py`, `trocas_api.py`, `ferramentas_api.py`, `equipe_api.py` | Servidor HTTP local; tarefas em `ml_core.JOBS` (filas `asr`, `render`, `visual`) e transcrições no dicionário `JOBS` do `app.py`. |
| Criação de projeto | Upload no estúdio (`/upload`), que transcreve e cria a pasta `Produto_para_Novo_data` | O projeto só existia depois da transcrição. |
| Modo automático | `automatico.py` + `automatico.js` | Já encadeava textos → vozes → takes → legenda → XML com pausas recuperáveis, mas exigia formulário por projeto: pasta de takes, vozes, autorização e upload manual. |
| "Demandas" | `demandas.py` / `demandas.js` | Eram as Microlead’s (troca de abertura por links e tempos), não as tasks do squad de ripagem. |
| Painel | `app.js` + `ferramentas.js` + `graphite.js` + `equipe.js` + `shell.js` | Nove itens de navegação, alguns injetados por scripts diferentes, mais a paleta Ctrl+K e atalhos duplicados: Painel, Projetos, Troca de potes, Continuar projeto. |
| Estúdio | `index.html` da raiz, com cerca de 30 camadas de JS; `studio-layout.js` organiza as etapas | Continua sendo a área de revisão detalhada, acessada pela VSL. |

Duplicações removidas da navegação:

- Painel e Projetos (agora a lista de VSL / Demandas);
- Troca de potes, Nova ripagem e Continuar projeto (agora a demanda abre o projeto);
- Experiência Studio e Equipe (agora em Ajustes);
- paleta de comandos.

Nada foi apagado: as rotas antigas continuam funcionando por link direto.
