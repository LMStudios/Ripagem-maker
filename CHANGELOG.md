# Notas de versão

## 3.19.2

- Salvar XML/relatório no app desktop: corrige o erro "A JavaScript error occurred in the main process (assert(!this.paused))". A janela Salvar como agora abre antes de baixar o arquivo, em vez de deixar o download parado enquanto você escolhe a pasta.

## 3.19.1

- "Revisei a frase e confirmo a adaptação" na própria frase agora sempre libera, mesmo mantendo o texto (a aprovação em lote continua exigindo a adaptação pronta).
- Novo "Descartar sugestão · manter a forma original": volta a frase ao texto sem a troca de forma (só com o nome novo) e libera a geração. Dá para reconsiderar depois.
- Conferir speakers: cada linha mostra o trecho original e, ao lado, a amostra da voz do speaker escolhido para comparar; trocar o speaker na lista troca a amostra. Nova opção "Nenhum destes · novo speaker…" cria um speaker novo para a frase. Quando o trecho original não estiver pronto, o botão "Preparar trecho original" gera na hora.
- Relatório: é enviado assim que o XML de entrega é gerado, sem depender de salvar a cópia.
- Windows: ffmpeg, OCR e os demais processos de preparo (como a preparação de takes) não abrem mais janelas de console; o andamento aparece só no app.
- Salvar uma cópia no Windows: se o arquivo de destino estiver aberto, no OneDrive ou em outro disco, a cópia é feita por cima em vez de falhar.

## 3.19.0

- Modo de uso: frases que negam a forma antiga ("No pill, nothing.", "nunca mais tomar comprimido") ou que falam de outro produto ("those blue pills", "sleeping pills", "tried every pill") ficam como estão, com o aviso "Mantida", em vez de virar a forma nova.
- "Revisei a frase e confirmo a adaptação" agora libera a frase mesmo quando você decide manter o texto original.
- Nova aba **3.0 Conferir speakers** em Falas: uma tabela só com as frases de speaker a conferir, com o trecho original, a frase nova, a sugestão de voz e o botão Confirmar lado a lado. "Aceitar as sugestões" confirma todas de uma vez.
- Lista de falas, vozes e conferência de speakers podem ser redimensionadas (puxe o canto para baixo ou para o lado) e o conteúdo se ajusta à largura sem quebrar.
- Preços e kits são detectados ao abrir o projeto. Numa demanda do Squad, quando os kits e preços da VSL batem com a tabela da task, as frases com os valores novos já são geradas automaticamente.

## 3.18.0

- Conectar ao Squad ganhou uma tela de entrada com o mesmo peso da tela de login do app: marca, o que a integração faz e o botão em degradê do Squad.
- Iniciar edição já monta o projeto da demanda: nome da task como nome do projeto, funil e produto novo (o que vem depois do " - " no nome), produto antigo, tipo (Ripagem ou Otimização), prazo, obs do gestor e tabela de preço.
- Logo depois de iniciar, o app pergunta se pode baixar a VSL. Enquanto baixa, a demanda aparece em Projetos recentes como "Baixando material…"; ao terminar, fica pronta para ripar.
- Sem link da VSL, ou se o download falhar, "Usar VSL baixada por fora" abre a Troca de potes com a mesma configuração da task para escolher o arquivo do computador.
- A Troca de potes aberta por uma demanda já vem com os produtos preenchidos e mostra a task (produtos, prazo, tabela e obs) em todas as etapas. Na etapa de preços e kits, a tabela da task preenche os valores e quantidades novos; na Otimização, a solicitação de preços já vem com os kits novos.
- O projeto fica ligado à task: aparece com o nome da demanda e o selo Squad, e o cartão da demanda passa a mostrar Abrir projeto.

## 3.17.0

- Integração com o Squad Ripagens: o editor entra com a conta do Squad (a sessão fica no cofre do computador) e vê as próprias tasks em Demandas do Squad e no topo do Painel, por prazo, com atrasadas e as do dia em destaque.
- Baixar material: a VSL do link da task (CDN, HLS .m3u8 ou arquivo compartilhado do Drive) é baixada para Ferramentas/Demandas do Squad. Se o link mudar no Squad, o cartão avisa para baixar a versão nova.
- Começar ripagem abre a Troca de potes já com a VSL baixada, sem reenviar o arquivo pelo navegador.
- Botões de etapa iguais aos do site: Iniciar edição (previsão), Corrigir previsão, Enviar p/ revisão, Concluí as alterações e Subir no VTURB, com as mesmas validações e confirmação. A gravação só acontece se a task ainda estiver na etapa mostrada, para não sobrescrever mudanças feitas no site. Nada muda no Squad.
- Ajustes → Aparência: novo tema **Squad**, com o visual do Squad Ripagens (fundo com brilhos, cartões de vidro, menu e botões principais em degradê violeta → ciano). O tema Ripagem continua como padrão; a escolha fica salva no computador e vale para o Painel e a Troca de potes.
- As etiquetas de etapa das demandas usam as cores de status do Squad.
## 3.16.1

- Corrige a ordem dos takes quando uma aparição aprovada precede a primeira menção falada do produto.

- Nome do produto dito em partes, com pausas ou pontos entre elas ("Gluco. Trust. Pro."), agora entra nas falas a trocar. Com três partes ou mais, vale mesmo quando a transcrição troca o speaker no meio do nome, comum em avatares.
- Conferência de voz: ao preparar as amostras, cada fala é comparada com a voz de cada speaker. Se soar como outra pessoa (ex.: outra mulher marcada como a principal), a fala fica com o speaker a confirmar na etapa Falas, com a sugestão de quem parece ser.
- Amostras para clonagem mais limpas: ficam de fora falas que não soam como o speaker, as bordas seguem as palavras, as emendas são suaves e o volume é uniformizado. O ElevenLabs recebe o pedido de remover o ruído de fundo ao criar a voz.
- Detecção do produto na imagem até 2× mais rápida em vídeos com avatar: entre as leituras completas, só a área do quadro que mudou é relida, na mesma escala.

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
