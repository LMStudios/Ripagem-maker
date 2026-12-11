# Notas de versão

## 3.17.4

- Demanda em texto livre é entendida: "baixar e começar o projeto da Golden Brain", "trocar Neurotonix por Golden Brain", "Neurotonix -> Golden Brain" e "VSL da Neurotonix para a Golden Brain" preenchem o produto novo (e o antigo, quando escrito). Quando a task não diz, o app sugere um produto que já conhece (pasta de takes ou outra demanda) citado no texto, e o editor só confirma.
- Faltando o produto novo, a VSL já começa a baixar enquanto o app pergunta. A pergunta continua na tela durante o download e a transcrição começa sozinha quando o editor responde.
- Erros de download em frase de editor: link sem permissão ("compartilhe como Qualquer pessoa com o link"), arquivo não encontrado, sem conexão. Antes, uma falha de rede aparecia como problema de "espaço em disco" com o texto técnico do erro.
- Tela da VSL mais limpa: o andamento das 10 etapas fica recolhido numa linha ("3 de 10 etapas prontas") e abre com um clique.
- A lista de demandas não espera mais o início automático: conferir a sessão e procurar o vídeo rodam em segundo plano. A busca do vídeo na pasta de VSLs tem limite de profundidade, de itens e de tempo, para pastas do Drive ou da rede não travarem a tela.
- Fechar o app não trava mais: no Mac, o app espera o motor por até 3 segundos e depois o encerra à força (exige o novo pacote de instalação do Mac); no Electron, o estúdio salvando uma alteração pergunta "Sair mesmo assim?" em vez de bloquear a saída em silêncio.
- Windows: nenhum programa auxiliar (FFmpeg, ffprobe) abre janela de terminal.
- Mac: se a janela do app for encerrada à força (Forçar Encerrar), o motor local se encerra sozinho em até 2 segundos. Antes ele ficava rodando escondido e a próxima abertura parava em "Feche a versão anterior do Ripagem Maker". Vem pela atualização normal, sem pacote novo.

## 3.17.3

- A tela inicial mostra o trabalho do dia: "Hoje" no topo, com uma linha por VSL, uma frase do que fazer e um único botão (**Começar**, **Resolver**, **Ver o problema** ou **Ver entrega**). Quando o app está trabalhando, a linha diz "Nada para você agora" e mostra o andamento.
- Entram em "Hoje": o que precisa do editor, o que entrega hoje ou está atrasado, o que o app está processando, a demanda colada ou recebida hoje sem prazo e o que ficou pronto para entregar hoje. Sem nada para hoje, a tela sugere a próxima entrega.
- Prazo em destaque: "Entrega hoje", "Entrega amanhã", "Atrasada · era ontem", "Entrega Seg 14/12".
- O resto das demandas e a busca ficam em **Todas as demandas**, recolhido. "Nova demanda" virou o botão discreto **+ Colar demanda**.
- Prazo lido em mais formatos: `12/12`, `12/12/2026`, `2026-12-12`, `12 de dezembro`, `hoje`, `amanhã`, e com os rótulos `Entrega`, `Data de entrega`, `Data limite`, `Vencimento` e `Due date`. Data sem ano que já passou há mais de 60 dias é lida como do ano seguinte.
- Demanda que já estava na pasta na primeira leitura, mas entrega entre ontem e amanhã, começa sozinha como as que chegam depois. A de prazo mais próximo começa primeiro.

## 3.17.2

- Revisão humana trecho a trecho na tela da VSL: menções duvidosas, quem fala e áudios com alerta aparecem um trecho por vez, com Anterior / Próximo e setas do teclado. Escolher uma opção já leva ao próximo trecho.
- Tela da revisão no visual do protótipo: player próprio com a onda real do áudio e o tempo (um toca por vez e para ao trocar de trecho), amostras de cada speaker lado a lado, opções maiores, "Sem palpite" quando o app não reconhece a voz, atalhos do teclado na tela, o trecho que falta pisca com o aviso ao lado do botão, o foco vai para **Confirmar e continuar** quando tudo foi respondido e o aviso final resume as escolhas ("4 trocados, 2 mantidos"). Enquanto o app trabalha, o card diz "O que está acontecendo".
- Novo: confirmar o speaker ("Há speaker a confirmar") e dizer que um áudio é de outro speaker direto na tela da VSL. A fala é gerada de novo com a voz certa.
- Takes sem gargalo, num clique ou sozinho: fala sem quantidade usa takes UGC sorteados; quantidade sem take na pasta usa takes sem quantidade (UGC, esteira, estoque); aparições do produto antigo na imagem são cobertas automaticamente; sem nenhum material, o trecho vira marcador para o Premiere e a montagem segue.
- Produto sem pasta própria de takes usa a pasta de UGC/genéricos da raiz.
- Montagem do áudio funciona com FFmpeg 6 ou mais antigo (antes falhava com "Option not found"; o FFmpeg 7+ segue igual).
- Limpeza de cópias duplicadas: fora do Mac (sem clonagem do APFS), nada é trocado e o app avisa, em vez de parar com erro no Windows.
- Takes cobertos só por marcadores para o Premiere agora preparam e exportam.
- Testes: vídeos sintéticos são gerados quando `tests/fixtures` falta; testes que dependem de casos reais de clientes são pulados sem eles.

## 3.17.1

- Demanda que chega pela pasta ou pelo endereço do squad começa sozinha, com a lista aberta: lê o produto novo, baixa a VSL do link da task e transcreve. O que já estava na pasta na primeira leitura espera um clique.
- O download da VSL começa antes da autorização de créditos. Autorizou durante o download, a transcrição começa sozinha no fim.
- Links da task: o app escolhe o de vídeo (nunca uma pasta do Drive), aceita Dropbox e tenta páginas de player. `Produto: Antigo -> Novo` preenche os dois.
- Menções com grafia parecida, voz de speaker e áudio com alerta são resolvidos no centro da tela da VSL, com um único botão **Confirmar e continuar**. "Retomar após revisar" saiu: ao voltar do estúdio, o app continua sozinho.
- **Mais ferramentas** só aparece para quem ligar em Ajustes → Automação.
- Ajuda ao passar o mouse em botões, campos, etapas e cards, no painel e no estúdio.

## 3.17.0

- O app abre em **VSL / Demandas**: um clique na demanda do squad cria ou retoma o projeto. O app localiza ou baixa a VSL, transcreve e segue no modo automático até a entrega, pausando só quando há uma decisão do editor.
- Demandas chegam coladas, por uma pasta compartilhada do squad ou por um endereço JSON. O app lê VSL, produto novo e antigo, oferta, modo de uso, prazo, squad e instruções, sem inventar o que falta.
- Cada VSL mostra o andamento real (transcrição, produto, speakers, menções, textos, falas, takes e entrega) e uma única próxima ação, com no máximo três botões na etapa.
- Navegação principal com três seções: VSL / Demandas, Ajustes e Ferramentas avulsas. Projetos, Microlead’s, Nomenclatura, Experiência Studio e Equipe foram para dentro dessas seções. A busca Ctrl/⌘ K saiu.
- Nova aba **Ajustes → Automação e demandas**: pasta de demandas, pasta das VSLs, pasta raiz dos takes, vozes padrão, idioma, autorização de consumo e limites de minutos de transcrição.
- Com a lista de VSL / Demandas aberta, um aviso aparece quando uma VSL fica pronta, passa a precisar do editor ou para com erro.
- Ferramentas avulsas ganham busca e reúnem Microlead’s, Nomenclatura VTurb e a troca de potes manual.
- Detalhes em [LEIA-ME-ESTEIRA.md](LEIA-ME-ESTEIRA.md).

## 3.16.0

- Nova aparência: paleta, tipografia, botões, campos, abas, avisos e diálogos seguem um único sistema visual no painel e na Troca de potes.
- Barra lateral organizada em grupos (Criar, Utilitários, Sistema) com ícones, e pode ser recolhida; a escolha fica salva.
- Busca rápida (Ctrl/⌘ K ou /) para ir a qualquer tela, começar uma ripagem ou reabrir um projeto recente, também dentro da Troca de potes.
- Em telas estreitas, a navegação vira uma faixa única com ícones, sem rolar a página para os lados.
- Os arquivos da interface são revalidados por ETag e ficam em memória no app local: reaberturas não baixam de novo o que não mudou.

## 3.15.6

- Comparação de quadros da detecção visual usa menos memória temporária e processamento, mantendo a leitura do OCR na resolução original da análise.

## 3.15.5

- Detecção visual no Windows usa um processo de OCR por vez e limita o paralelismo interno da leitura e das miniaturas.
- Configuração inicial de login no Windows para o projeto da equipe, com convite por código dentro do aplicativo.

## 3.15.4

- O XML do Premiere declara takes e B-rolls das faixas de sobreposição apenas como vídeo, evitando divergências de áudio ao vincular esses arquivos no Windows.

- O XML explicita o formato mono ou estéreo das falas e os caminhos locais com letras de unidade no Windows.

## 3.15.3

- A geração manual processa as falas prontas mesmo quando outras ainda precisam de revisão do modo de uso.

## 3.15.2

- Busca e instalação de atualizações do código dentro do app para usuários com login de equipe.
- O app aguarda o término das tarefas, verifica o pacote e reabre após instalar na edição Electron atualizada.

## 3.15.1

- Caçar B-rolls está disponível em Ferramentas avulsas, com busca, prévia e download sem precisar abrir um projeto.
- Na Troca de Potes, as sugestões começam na primeira menção ao produto. Os clipes escolhidos entram na faixa V3 do XML.
- Busca, cartões e botões se reorganizam em janelas estreitas.

## 3.15.0

- Busca de B-rolls no TikTok e no Pinterest pelo aplicativo instalado, com detecção de texto na tela e marca-d’água.
- Clipes já baixados podem ser reutilizados em outras falas.

As notas das versões anteriores estão no [histórico de versões](https://github.com/LMStudios/Ripagem-maker/tree/442d4eb5744b0a4dc46f4df47eea62f92fbec6dd).
