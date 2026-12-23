# Notas de versão

## 3.43.0
- Criar cena parecida: em Takes, na aparição do produto antigo, o app gera uma cena com a mesma pose e o produto novo. Primeiro sai a imagem (cerca de US$ 0,04). O vídeo (cerca de US$ 0,07 por segundo) só é gerado quando você manda, e o valor aparece no botão.
- A cena entra na montagem e no XML só depois da sua aprovação, e só naquele trecho. Você também pode guardar o vídeo na pasta de takes.
- Para usar, cole em Ajustes uma chave do Google com faturamento ativo, em "Google · cenas parecidas (pago)". Ela é separada da chave gratuita do modo de uso. Sem ela, o resto do app funciona como antes.

## 3.42.0
- Modo de uso: com a chave do Gemini em Ajustes, a IA lê o roteiro inteiro e adapta o argumento, não só a palavra. Falas sobre concorrentes e remédios ficam como estão. Sem a chave, essas falas esperam você em Falas, e são mais do que antes.
- Preços que batem com a tabela da task seguem sozinhos. Só a dúvida pede conferência, com o motivo.
- Vozes: depois que você libera os créditos da VSL, o app clona a voz de cada speaker e só pergunta na dúvida. Para escolher à mão, desligue "Escolher a voz de cada speaker" nos ajustes das VSLs.
- Banco de vozes: a mesma pessoa usa a mesma voz nas próximas VSLs deste computador, sem clonar de novo. Se o ElevenLabs pedir verificação, a voz fica escolhida e você continua depois de verificar.
- Speakers: o app compara a voz de cada fala e corrige quem está falando. Na dúvida, abre o cartão com as amostras.
- App mais leve: o modo Leve vem ligado e usa até metade do processador. Se o computador estiver livre, escolha Rápido em Ajustes, em "Enquanto o app trabalha".
- Windows: a leitura da imagem usa a placa de vídeo quando ela dá o mesmo resultado e é pelo menos 2 vezes mais rápida. Se falhar, volta ao processador.
- A lista de VSLs abre mais rápido, e as tentativas da mesma VSL ficam num item só. Nada é apagado.
- O relatório de uso mostra onde as VSLs param e por quê.
- Nomes de remédios, como Ozempic, não são mais trocados pelo nome do produto novo.

## 3.41.5
- A revisão aceita o nome novo completo quando ele inclui o antigo, como Glycoreset Pro. A checagem ainda sinaliza ocorrências separadas de Glycoreset.

## 3.41.4
- Resolva as pendências finais de modo de uso e de menções na própria tela da VSL. Ouça o trecho, corrija a fala ou mantenha o original com um motivo e continue para o XML.

## 3.41.3
- A validação distingue preço por dia de frequência de uso. Quando houver uma pendência real, a tela da VSL abre a fala que precisa de revisão.

## 3.41.2
- Adaptações confirmadas entram na ficha do produto e podem ser reaproveitadas em demandas com o mesmo modo de uso. A equipe compartilha esses exemplos ao entrar na conta do Ripagem Maker.

## 3.41.1
- Confirme uma adaptação de modo de uso por vez na tela da VSL. O app aproveita a instrução registrada na demanda ou na ficha antes de adaptar as falas.

## 3.41.0
- Troca de modo de uso feita pelo app: na ripagem automática, quando o produto novo tem outra forma (ex.: adesivo → conta-gotas), o Gemini reescreve as falas do modo de uso sozinho e o app confere cada uma com as mesmas regras da confirmação manual. As que passam ficam confirmadas e o trabalho continua. Só sobra para você o que não dá para adaptar sem inventar dose ou mecanismo, e a tela diz quantas são. Sem a chave do Gemini, a tela explica onde colocá-la.
- Menos alertas falsos de dose: "Once your box arrives" ("quando a caixa chegar") não conta mais como "uma vez ao dia". Quando a instrução confirmada do produto novo já diz "debaixo da língua", falas com "under your tongue" deixam de ser marcadas como procedimento sem orientação.
- Aba Produto na tela da VSL: mostra o nome do produto antigo que o app procura nas falas, quantas vezes a transcrição escreveu esse nome, as outras grafias (ex.: GLPro, GLP Pro, Gel Pro) e frases de exemplo. Dá para corrigir o nome ou marcar grafias a qualquer momento: "Confirmar e buscar" busca as frases de novo e o trabalho continua sozinho. Falas que não mudam ficam como estavam.

## 3.40.1
- Task alterada no Squad depois de iniciada: o app acompanha. Se a task virou otimização (ex.: Glucobase marcada como ripagem por engano), a VSL que já tinha começado passa a mexer só nos preços e kits da tabela da task e continua sozinha. O que já tinha sido feito fica guardado na pasta do projeto. Se a VSL ainda estava transcrevendo, ela já termina como otimização.
- Mudanças de produto, tabela de preços e prazo na task também chegam à VSL já iniciada. O que você corrigiu no app e não mudou no Squad continua como você deixou.
- Se a task mudou depois da entrega, ou virou ripagem quando já era otimização, a VSL pede "Recomeçar" em vez de mexer sozinha.

## 3.40.0
- Microlead com link que não baixa: quando o Drive pede login ou bloqueia o download, a tela da ML diz qual vídeo falhou e o motivo, mostra o link de cada vídeo ("Abrir link para baixar") e deixa arrastar ou escolher o vídeo do computador. Com o arquivo escolhido, "Montar microlead" usa ele no lugar do link e entrega o vídeo e o XML como antes. Dá para trocar o arquivo; só o vídeo que falhou precisa ser escolhido.
- Otimização só de preços sem precisar avisar: quando a VSL já fala do produto novo (ex.: VSL MOD do próprio funil, como Erehoney → Erehoney), o app entende que não há produto para trocar. Não pergunta o nome, não troca menções nem modo de uso, e segue só com os preços e kits da task.
- No cartão "Confirme o produto antigo", confirmar o nome do próprio produto novo também vira otimização de preços (antes dava erro de "mesmo nome").

## 3.39.0
- O app confirma o nome do produto antigo com você antes de buscar as frases. Quando a task não diz o nome, ele mostra o nome que ouviu na VSL e espera o seu "Confirmar e buscar": nada é buscado nem trocado com um nome que ninguém confirmou. Antes, um nome mal escrito pela transcrição (ex.: "Eregummy" escrito "Arigami") era aceito sozinho e a busca pegava os trechos errados.
- Grafias da transcrição: o cartão "Confirme o produto antigo" mostra as outras formas como a transcrição escreveu o nome (ex.: Arigami, Origami, Erigami), já marcadas, e até 3 frases com o nome destacado e o tempo na VSL. Se o nome certo for outro, corrija no campo: o nome que o app ouviu aparece marcado junto das outras grafias, e todos esses trechos são encontrados. Marcar outro nome sugerido traz junto todas as grafias dele. Em "Outra grafia" dá para incluir formas em duas palavras (ex.: Eri gummy).
- Nome da task conferido com o áudio: quando a task (ou você) informa o nome, o app confere na transcrição. Se a transcrição não escreve esse nome, ou escreve outro com muito mais frequência, o cartão avisa (ex.: "A task diz Eregummy, mas a transcrição escreveu Arigami 10 vezes") antes de buscar. Quando o nome bate, nada muda: segue sozinho como antes.
- Vale em todos os caminhos: Nova ripagem, piloto automático, tela da VSL, tasks do Squad e "Preparar sozinho". A VSL aparece em "Hoje" com "Confirmar nome". Depois do clique, o app busca as frases e continua sozinho, sem precisar de "Continuar". A transcrição e a leitura do vídeo já ficam prontas enquanto isso.
- A pendência fica salva no projeto: fechar o app ou reabrir o projeto mostra o mesmo cartão. As grafias confirmadas vão para a ficha do produto, e a próxima VSL dele já as reconhece.
- Otimização de preços e kits não muda: não busca o nome do produto e não pergunta nada.

## 3.38.1
- Preparar sozinho: quando chegam várias tasks juntas, cada uma começa na sua vez (antes, só a primeira começava). Uma task restaurada de "Não vou fazer" espera o seu clique.
- As vozes só são liberadas pelo seu clique em "Gerar vozes e continuar". Um "Tentar novamente" de outra etapa não gasta créditos de voz.
- VSL arquivada não volta a andar sozinha: nem quando termina uma transcrição que estava em andamento, nem com nova tentativa automática, nem quando você salva uma chave de voz nova.
- "Recebidas do Squad" tira da lista a task que já começou sozinha. Dispensar uma task que já tinha começado também arquiva a VSL.

## 3.38.0
- Nova opção em Ajustes → Ao receber uma demanda: "Preparar sozinho quando a task chega do Squad". Vem desligada. Ligada, a task nova de ripagem ou otimização atribuída a você já baixa a VSL, transcreve, prepara as falas e faz a leitura do produto antigo no vídeo, com a tela inicial aberta. Para antes das vozes: a VSL aparece como "Preparada" com o botão "Gerar vozes e continuar". A transcrição respeita os limites de minutos.
- As tasks que já estavam na caixa quando a opção foi ligada esperam o seu clique, menos as que entregam de ontem a amanhã. Task em edição, ML e task que você tirou da tela nunca começam sozinhas.
- Arquivar direto da tela inicial: cada VSL de "Hoje" tem um botão Arquivar. Se o app estava trabalhando nela, pausa. As arquivadas ficam em Todas as demandas → Histórico arquivado, com o botão Restaurar, e a busca também as encontra.
- Task do Squad que você não vai fazer: botão "Não vou fazer" em Recebidas do Squad. Some da tela só neste computador (no Squad nada muda) e pode voltar pelo Histórico arquivado.
- VSL arquivada que volta da revisão pedindo ajustes reaparece sozinha na tela inicial.

## 3.37.0
- Conjunto de VSLs de teste (para quem mantém o app): `python qa/conjunto_vsls.py "<pasta>"`. A pasta tem uma subpasta por VSL já aprovada (a cópia da pasta do projeto). O app refaz a busca do produto e a etapa de textos da ripagem automática e compara com o que foi aprovado: quais falas troca, o texto novo (produto, preço/kit e modo de uso) e os momentos que recebem takes. Sai um relatório "igual/diferente" por VSL, com cada diferença e o tempo na VSL.
- Não gera voz nem altera a pasta aprovada; trabalha numa cópia. Na primeira vez guarda o aprovado em gabarito.json, e as próximas versões do app comparam com ele.

## 3.36.0
- A voz nova soa mais como a do mesmo speaker no vídeo original. O app mede o som desse speaker nas frases originais (graves, médios e agudos, em 7 faixas) e corrige a fala nova em no máximo 6 dB por faixa, sem mudar o volume, que continua igual ao do trecho original.
- A correção só fica se, medida de novo, a fala nova ficou mais parecida com o original; senão a fala segue como veio. O relatório da fala guarda as faixas corrigidas e a diferença antes e depois.
- Vale para as falas geradas a partir de agora (ou ao gerar de novo). Não muda nada na tela.

## 3.35.0
- A música de fundo não cai mais nas falas novas. O app separa a música do vídeo original só na janela de cada troca (25% maior que a frase, para caber a fala nova mais longa) e mantém a música por baixo da voz nova. Roda no próprio computador, enquanto os takes são preparados; para 20 trocas leva menos de um minuto a mais.
- No XML, a música vai numa trilha de áudio própria ("MÚSICA SOB A FALA"), alinhada com a fala nova: baixe o volume ou desligue no Premiere se preferir. O áudio da montagem e o vídeo renderizado já saem com ela.
- Nada piora: sem música no trecho, ou se a transcrição ainda ouvir a fala antiga na música separada, aquela troca fica como antes. Com a trilha separada do editor, a função não é usada.
- Na primeira vez, o app baixa o separador de música (cerca de 67 MB), uma vez só.

## 3.34.0
- Light leak na entrada e na saída de cada bloco de takes. Takes encostados um no outro formam um bloco só; a transição dura menos de 1 segundo, centrada no corte, numa trilha de vídeo acima dos takes no XML (mova ou apague no Premiere). Também entra no vídeo renderizado.
- Dois light leaks muito perto um do outro (menos de meio segundo) ficam só no primeiro.
- O app vem com três modelos de luz quente. Para usar os light leaks da equipe, crie uma subpasta "Light Leaks" (ou "Transições") na pasta de takes ou na pasta acima dela; os vídeos de lá passam a ser usados no lugar e não entram como takes.

## 3.32.0
- A ficha do produto agora é da equipe: o que um editor confirma (forma, modo de uso, preço cheio, dias por frasco, pasta de takes) vale para todos, e a próxima VSL do mesmo produto não pergunta de novo. Sem internet ou sem a conta da equipe, a ficha deste computador continua valendo e é enviada depois.
- As grafias do nome que a transcrição ouviu e que foram confirmadas numa VSL entram na ficha. Na próxima VSL desse produto, as menções com essas grafias já são encontradas sem parar em "grafia aproximada".
- A pasta de takes escolhida para um produto é lembrada pelo nome. Se a pasta tiver outro nome que o do produto, o app acha sozinho nas próximas.
- Se a ficha disser uma forma e a demanda outra, o app pergunta uma vez qual vale, com dois botões, e corrige o outro lado.
- Precisa da migração nova do banco (fichas_produto). Antes dela, a ficha fica só no computador, como antes.

## 3.31.6
- Na tela simplificada da VSL, use **Entregar com pendências marcadas** quando uma menção do produto antigo bloquear o XML. Confirme para manter o áudio original nesses trechos e exportar as falas prontas e os takes, com marcadores para correção no Premiere.
- Quando a amostra de um speaker é curta demais para clonagem, o app orienta a escolher uma voz existente ou manter o áudio original.

## 3.31.5
- A troca de modo de uso não pega mais a forma de outro remédio. "Take the pill" logo depois de falar do Viagra (ou de receita, farmácia, outro medicamento) fica como está, e trechos antes da apresentação do produto só entram quando a forma é apresentada como dele ("this capsule", "one capsule"). O mesmo vale para a conferência final e para os marcadores "FORMA ANTIGA NA IMAGEM?".
- Sem o modo de uso do produto novo na task, o app pergunta uma vez só ("Qual é o modo de uso do produto novo?") e readapta todas as frases com a dose certa. A resposta fica guardada para as próximas VSLs do mesmo produto.
- Na revisão de modo de uso, os trechos com aviso vêm primeiro e os sem aviso podem ser confirmados de uma vez.
- O painel do administrador ganhou o bloco Ciclo com a revisão: alterações e decisões por VSL, entregas sem parada e motivos de retorno. Precisa da migração nova do banco; antes dela, o app continua enviando os relatórios sem esses números.

## 3.31.4
- Quando o vídeo inteiro não cabe na janela, o preparo automático encaixa o take no tempo disponível e preserva os intervalos vizinhos.
- O XML avisa se a montagem perder todos os takes planejados. Na entrega de revisão, o app tenta recuperar as janelas que versões anteriores deixaram apenas como marcadores, usando os materiais já salvos.

## 3.31.3
- Na revisão de modo de uso da tela da VSL, cada trecho já mostra o que o app achou (por exemplo, uma dose diferente da instrução confirmada) antes de você confirmar.
- Se a frase estiver correta, explique por quê no campo do próprio trecho e confirme sem reescrever. O aviso diz qual trecho precisa de ajuste e abre esse trecho.

## 3.31.2
- O app confere sozinho o que mais volta da revisão. "Suprimento de 90 dias" conta como kit de 3. Preços são falados por extenso. A voz nova sai no mesmo volume da fala original. As grafias do produto que você já aprovou passam a ser reconhecidas nas próximas VSLs, também nas legendas e na conferência final.
- Cada fala gerada é ouvida pelo app. Se o número, a moeda ou o nome do produto não bater com o texto, ela é gerada de novo uma vez. Só a que continuar diferente aparece para você ouvir, com a opção Gerar de novo.
- Exporte o vídeo do Premiere na pasta "Exportações do Premiere" do projeto. O app confere sozinho o áudio, a imagem e a legenda e avisa quando está tudo certo. Se achar algum ponto, o botão Ver pontos mostra onde. Kits e preços antigos, moeda de outro país e a forma antiga do produto também entram nessa conferência.
- Quando a VSL mostra a forma antiga do produto na imagem, o XML traz um marcador "FORMA ANTIGA NA IMAGEM?" no trecho. A quantidade de speakers da task do Squad já entra na transcrição.
- Internet caiu ou o serviço ficou instável? O app tenta de novo sozinho depois de 30 s, 2 min e 5 min, sem botão. Se o app fechar no meio, a VSL continua sozinha ao abrir de novo.
- Ajustes agora tem só três abas: Essencial, Avançado e Versão. Idioma e limites da transcrição ficam recolhidos. As Ferramentas avulsas saíram da barra lateral e ficam em Ajustes → Avançado, com a opção de mostrar na barra.
- Quando a revisão do Squad pede ajustes, a VSL mostra o que foi pedido e o motivo (produto antigo, kits e preços, áudio, imagem, legenda, modo de uso ou speaker). Em Ajustes → Avançado, Qualidade das entregas mostra alterações e decisões por VSL, quantas saíram sem nenhuma parada e os motivos de retorno mais comuns.

## 3.31.1
- Crie um projeto de VSL na tela inicial, com link ou vídeo do computador, sem precisar de uma demanda do Squad.
- Interrompa o download, o preparo ou a automação pela tela da VSL. Se a transcrição já começou, use Parar após a transcrição para salvar o resultado e pausar antes das próximas etapas.
- Voz recusada pelo ElevenLabs (ex.: "voice_sample_too_short", a voz foi criada com uma amostra curta demais): a VSL não repete mais o mesmo erro em "Tentar novamente". Ela para em "Escolha a voz do speaker", mostra o motivo e a voz recusada e gera as falas que faltam com a voz nova.
- A voz escolhida na tela da VSL passa a valer mesmo quando o projeto tinha outra voz salva para o speaker na etapa Falas. Antes, a voz antiga continuava sendo usada.

## 3.31.0
- Antes de começar uma VSL pela tela inicial (Começar, Iniciar edição das tasks do Squad, Colar demanda ou início automático), o app pergunta se o produto novo tem outra forma ou outro modo de uso. Com "Sim", o editor escolhe a forma original e a nova e, se tiver, o modo de uso novo. A adaptação e a conferência do modo de uso passam a acontecer nesses caminhos também. Se a task já diz a troca ("cápsulas para gotas") ou que não muda ("sem troca"), a pergunta não aparece.
- Tasks de ripagem e otimização do Squad: a previsão é enviada depois da transcrição, com as menções já contadas. Em Iniciar edição, o app abre a tela da VSL, baixa e transcreve. A task continua "A iniciar" no Squad até a previsão ser enviada pelo card "Envie a previsão ao Squad". A resposta sobre o modo de uso vem marcada. Antes, pela tela inicial, a previsão nunca era enviada.
- Mesma VSL de novo (outra demanda, Recomeçar do zero ou outro download do mesmo vídeo): o app reconhece o vídeo pelo conteúdo e pergunta se reaproveita a transcrição e a leitura da imagem do projeto anterior. Reaproveitar não envia nada ao serviço de transcrição nem conta minutos. Textos, vozes, takes e XML são feitos de novo.
- A retomada de uma transcrição já paga (app fechado no meio, por exemplo) voltou a funcionar: o app procurava o vídeo no lugar de onde ele já tinha saído.
- Takes, congelamentos e imagens dos takes são gravados pela placa NVIDIA (NVENC) quando ela grava de fato. Se a placa falhar, o app volta para o processador sozinho.
- A leitura da imagem do piloto automático e da pasta de exportações roda com prioridade baixa e deixa um núcleo livre, para o computador não travar.
- Windows: o motor passa a ler a imagem pela placa de vídeo (DirectML, em placas NVIDIA, AMD ou Intel). O app testa a placa sozinho uma vez e só liga se a leitura sair igual e mais rápida. Ajustes → "Leitura da imagem com a placa de vídeo" mostra o resultado. Requer o instalador novo do Windows.
- A recuperação de voz bloqueada do ElevenLabs está incluída. Escolha outra voz da conta ou mantenha o áudio original com marcador no XML.

## 3.30.11
- Se o ElevenLabs bloquear uma voz, o app continua com os outros speakers. Na tela da VSL, escolha outra voz da conta ou confirme que quer manter o áudio original. O XML marca essas falas para revisão.
- O resultado da geração informa quantas falas ficaram pendentes.

## 3.30.10
- A preparação dos takes usa a primeira troca de produto aprovada ou uma grafia semelhante quando o nome exato não aparece na transcrição. Alterações só de preço não contam como primeira menção.
- Falhas na conta do serviço de voz direcionam para Ajustes, sem pedir uma gravação para cada trecho afetado.
- A previsão da demanda no Squad pode preencher a quantidade de menções com a contagem da transcrição.
- A transcrição local roda em prioridade baixa e oferece aceleração opcional com NVIDIA no Windows, com retorno à CPU em caso de falha.

## 3.30.9
- Busca visual de takes mais rápida no Mac.
- A revisão de vozes avisa quando uma amostra não corresponde a nenhum speaker identificado.

## 3.30.8
- Na escolha de voz de cada speaker, clone a voz a partir da amostra do próprio speaker ou escolha uma voz da sua conta pelo nome. Não é preciso copiar o ID.
- Quando o ElevenLabs pede verificação de uma voz clonada, o app volta para a escolha de voz daquele speaker em vez de indicar chave inválida.
- Ouça as falas de preço que o app não confirmou e marque se o preço está certo ou se a fala deve ser gerada de novo.
- Informe a pasta de takes na tela da VSL também em projetos abertos fora das demandas.

## 3.30.7
- A esteira mostra a ação para resolver pendências de voz, confirmar o produto ou preparar uma nova entrega.
- A geração valida IDs de voz antes de começar, interrompe o lote em erros definitivos do serviço e deixa as amostras visíveis na revisão de speakers.
- A leitura visual recorre à CPU quando o CoreML fica indisponível e evita salvar leituras vazias após falhas.
- A esteira recupera a última versão válida de arquivos locais danificados e melhora os avisos de erro e a retomada da prévia.

## 3.30.6
- Os cartões das VSLs mostram a etapa atual e o progresso. As demandas recebidas do Squad usam o mesmo visual.
- Clique na forma de onda para navegar pelo áudio durante a revisão.
- O primeiro acesso sugere uma pasta de trabalho e mantém a opção de escolher outro local.
- Foram ajustados o layout da revisão de falas e a apresentação dos alertas.

## 3.30.5
- Ouça a fala original e localize o arquivo isolado na pasta pela tela de falhas de voz.
- Quando três ou mais falas falham, confirme o pulo em lote. O XML conserva o áudio original e marca cada pendência.
- O relatório local registra decisões editoriais, timecodes e falhas recorrentes de geração de voz.
- Comparações explícitas de preço são preservadas. O cartão da fala mostra tentativas com falha e quantas falas receberam o mesmo erro HTTP.

## 3.30.4
- Em Regerar VSL, duplique com as edições ou recomece do zero usando o vídeo já baixado. O trabalho original é preservado.
- Crie um novo speaker pela tela simplificada. A próxima letra aparece nas falas seguintes.
- Mantenha a fala original durante a revisão da oferta ou confirme um alerta do roteiro com um clique.
- Importe um áudio e passe para a próxima falha sem repetir a geração em lote. Você também pode aceitar o áudio original e marcar a pendência no XML.

## 3.30.3
- Quando duas falas ocuparem o mesmo trecho, compare os textos e escolha qual fica na própria VSL.
- Edite ou confirme com justificativa os alertas do roteiro na tela simplificada. A checagem volta a rodar antes de continuar.

## 3.30.2
- Resolva as pendências de texto, identificação e speakers na própria VSL. O estúdio completo fica em Mais ferramentas.
- Em Usar sugestões restantes, o app preenche apenas os speakers sem resposta. Confira e clique em Confirmar speakers para continuar.
- Quando a oferta divergir, confira os três kits originais e revise as frases com os novos preços antes de gerar áudio.

## 3.30.1
- A busca visual em segundo plano deixa as falas avançarem. A edição reaproveita os quadros já lidos quando chega aos takes.
- A conferência de falas inclui sugestões de grafias semelhantes do produto. Projetos interrompidos antes da aprovação podem recuperar as sugestões usando a transcrição salva.
- A ação Corrigir identificação abre os campos de produto e grafias diretamente no estúdio.

## 3.30.0
- Abra uma demanda atribuída pelo Squad em VSL / Demandas para aproveitar a identificação, a nomenclatura e os dados já preenchidos na task.
- Na troca de potes, confira as falas que pedem decisão. A busca visual começa em paralelo quando o produto original já é conhecido. Escolha uma pasta de takes e confira no Premiere os intervalos marcados no XML.
- A microlead usa os dois recortes informados no Squad. A otimização de valores analisa os preços na segunda metade e preserva a imagem por padrão.
- As opções do estúdio ficam em Mais ferramentas. Salvar o XML encerra a medição do projeto. A legenda segue opcional.

## 3.29.0
- Revise menções, speakers e alertas de áudio trecho a trecho em VSL / Demandas. Ouça a frase com a forma de onda, compare as vozes e confirme as escolhas para seguir.
- Novas demandas da pasta ou do feed começam a ser preparadas enquanto o painel está aberto. O download pode começar antes da autorização de créditos, que continua necessária para transcrever e gerar falas.
- A cobertura tenta takes genéricos quando falta material do kit e marca os intervalos restantes para ajuste no Premiere.
- A montagem de áudio é compatível com FFmpeg 6. O app explica quando a limpeza de cópias depende do macOS.

## 3.28.0
- VSL / Demandas reúne o andamento dos projetos e aponta a próxima ação do editor. A lista avisa quando uma VSL fica pronta, requer revisão ou encontra um erro.
- Importe uma demanda colando o texto, configurando uma pasta compartilhada ou usando um endereço JSON. O fluxo pode localizar a VSL e avançar após autorização, respeitando os limites de transcrição.
- O menu principal reúne VSL / Demandas, Ajustes e Ferramentas avulsas. O painel tem acesso direto às Demandas do Squad.
- Em Ajustes → Automação e demandas, configure as pastas, as vozes, o idioma e os limites de transcrição.

## 3.27.0
- Em Demandas do Squad, prepare microleads, otimizações e ripagens a partir dos dados da task. Acompanhe o andamento no mesmo painel.
- Monte a microlead com os dois trechos da task e exporte o vídeo, o XML ou os dois. O app pode detectar o pitch no vídeo final.
- Abra a otimização com a tabela de preços da task e busque valores na segunda metade da VSL.
- Confira os nomes previstos para a entrega e os dados ainda pendentes no Squad. Os nomes de arquivo são adaptados aos caracteres aceitos pelo Windows.

## 3.26.0
- Compare o áudio original e o novo de cada fala com alguns segundos de contexto.
- Transcrições enviadas ao serviço podem ser retomadas, e o Whisper local reaproveita o modelo carregado.
- Exporte XMLs do Premiere com a mesma base de geração e use a pasta vigiada para conferência do vídeo e tratamento de SRT.
- Veja gráficos de produtividade nos relatórios da equipe e gerencie os perfis do produto, incluindo a regra de meses por kit.
- O Microlead’s detecta o pitch da VSL base. Falhas passageiras de geração de voz recebem novas tentativas automáticas.

## 3.25.0
- Projeto de demonstração com VSL, takes e falas geradas no computador, sem chave ou créditos.
- A etapa Falas mostra o número de áudios por gerar, os caracteres e o custo estimado quando o preço do serviço está configurado.
- Entrega concentra a geração do XML. Prévia fica opcional e a legenda pode ser feita depois, com opção de baixar o pacote XML + SRT.
- A navegação da Troca de potes dá acesso ao Painel e aos Projetos. A paleta Ctrl/⌘ K ganhou atalhos para as ações do projeto aberto.

## 3.24.0
- A otimização pode preencher os valores dos kits a partir da task do Squad e mostra as falas antes e depois para revisão.
- A otimização continua limitada à segunda metade da VSL. A troca manual de valores está disponível quando o projeto começa sem task.
- Avatar HeyGen agora funciona como ferramenta avulsa e em Speaker em cena. Takes aprovados entram no XML com o áudio da fala separado.
- Inclui as correções da 3.23.1 na entrada do fluxo, na revisão dos speakers, na busca visual e nas novas tentativas do Gemini.

## 3.23.1
- Quando o Gemini está sobrecarregado (HTTP 503), o app tenta de novo sozinho até 3 vezes antes de avisar. Antes, essas falhas passageiras interrompiam a adaptação do modo de uso.
- A atualização online passa a conferir se o motor do Mac tem todos os módulos que o código usa. Isso evita falhas como a de Preparar áudio e espaço na timeline, que parou 9 vezes seguidas por falta de um módulo. Os próximos instaladores incluem esses módulos.
- O relatório de uso separa as paradas para o editor resolver, como falta de vídeo de um kit ou uma seleção que mudou, das falhas de verdade.
- Continuar ripagem e Iniciar otimização não geram mais erro ao abrir. Na otimização, o botão mostra Buscar preços na segunda metade, e o modo automático e os campos avançados ficam ocultos, como previsto.
- Conferir speakers ganhou seleção em lote. Marque as frases (Shift+clique marca uma sequência) e confirme como estão ou troque todas para um speaker, inclusive um speaker novo.
- Quando a busca do produto na imagem é pedida, a leitura em segundo plano do mesmo projeto é interrompida e a busca começa na hora. Os minutos já lidos são reaproveitados. Antes, a busca podia esperar até 12 minutos na fila.
- O relatório de uso passa a registrar o arquivo, a linha e a mensagem dos erros da interface, e o tipo e o local das falhas das tarefas. Trechos entre aspas e caminhos são removidos. Pedidos interrompidos ao sair da página e o teste da placa de vídeo não contam mais como lentidão.

## 3.23.0
- Nova logo em preto e azul Miami, com o símbolo do Ripagem Maker no app e nos instaladores.
- A troca de forma distingue a apresentação do produto de comparações e críticas. O Gemini usa o contexto do roteiro e exemplos de correções anteriores.
- A nova checagem de roteiro aponta contradições na forma do produto, nos preços e nos kits antes de gerar o XML.
- A demanda pode preencher a forma, o modo de uso, as vantagens e os dados de oferta. Preço cheio, economia, desconto e custo por dia usam a tabela nova quando os dados necessários estão confirmados.
- O classificador local aproveita correções do editor quando elas passam pela validação do app.

## 3.22.0
- A busca visual distribui a leitura e o ajuste das bordas entre processos conforme os recursos disponíveis.
- A leitura em segundo plano prioriza a segunda metade durante a transcrição e reaproveita os quadros já lidos.
- A aceleração por GPU é opcional. O app mantém a CPU se o teste local detectar diferenças ou se a GPU não for mais rápida.

## 3.21.0

- Equipe ganhou um dashboard para administradores com volume de ripagens, produtos, etapas, recursos usados e alertas.
- O dashboard tem filtros e exportação em CSV. Editar acessos e Relatórios continuam disponíveis na tela Equipe.
- O app sincroniza também os resumos de projetos em andamento e atualiza os dados na entrega.

## 3.20.0

- Modo de uso: o texto final de cada frase adaptada, editada ou vinda do Gemini é conferido antes de liberar a voz. Sinais da instrução antiga bloqueiam a confirmação, a menos que haja uma justificativa registrada.
- Mais frases de uso detectadas sem a palavra da forma ("cola na pele", misturar em bebidas, gotas em água, tomar por dia, mastigar). Sabor, textura e quantidade por embalagem ficam pendentes em vez de troca automática.
- Conferência final do modo de uso no roteiro inteiro, inclusive nos trechos que ficariam com o áudio original. O XML só é gerado quando cada trecho estiver substituído ou descartado com motivo. Varredura opcional com o Gemini.
- Ficha do produto novo no perfil do produto (forma, via, instrução, descrição, embalagem e sabor).
- Relatório do modo de uso em HTML, também gerado junto de cada XML.
- Etapas de Prévia e Legendas desativadas no fluxo guiado: depois de Takes, o fluxo segue para a Entrega.
- Nova ferramenta avulsa para gerar áudios em lote com voz existente ou clonagem autorizada.
- Ripagem automática entrega o XML sem gerar legendas.
- Os instaladores incluem a correção do diálogo Salvar como. O download começa depois da escolha do destino.

## 3.19.1

- "Revisei a frase e confirmo a adaptação" na própria frase agora sempre libera, mesmo mantendo o texto (a aprovação em lote continua exigindo a adaptação pronta).
- Novo "Descartar sugestão · manter a forma original": volta a frase ao texto sem a troca de forma (só com o nome novo) e libera a geração. Dá para reconsiderar depois.
- Conferir speakers: cada linha mostra o trecho original e, ao lado, a amostra da voz do speaker escolhido para comparar; trocar o speaker na lista troca a amostra. Nova opção "Nenhum destes · novo speaker…" cria um speaker novo para a frase. Quando o trecho original não estiver pronto, o botão "Preparar trecho original" gera na hora.
- Relatório: é enviado assim que o XML de entrega é gerado, sem depender de salvar a cópia.
- Windows: ffmpeg, OCR e os demais processos de preparo (como a preparação de takes) não abrem mais janelas de console; o andamento aparece só no app.
- Salvar uma cópia no Windows: o instalador completo tenta uma cópia direta quando o Windows recusa renomear o arquivo temporário.

## 3.19.0

- Modo de uso: frases que negam a forma antiga ("No pill, nothing.", "nunca mais tomar comprimido") ou que falam de outro produto ("those blue pills", "sleeping pills", "tried every pill") ficam como estão, com o aviso "Mantida", em vez de virar a forma nova.
- "Revisei a frase e confirmo a adaptação" agora libera a frase mesmo quando você decide manter o texto original.
- Nova aba **3.0 Conferir speakers** em Falas: uma tabela só com as frases de speaker a conferir, com o trecho original, a frase nova, a sugestão de voz e o botão Confirmar lado a lado. "Aceitar as sugestões" confirma todas de uma vez.
- Lista de falas, vozes e conferência de speakers podem ser redimensionadas (puxe o canto para baixo ou para o lado) e o conteúdo se ajusta à largura sem quebrar.
- Preços e kits são detectados ao abrir o projeto. Numa demanda do Squad, quando os kits e preços da VSL batem com a tabela da task, as frases com os valores novos já são geradas automaticamente.

## 3.18.1

- Ao trocar de projeto, o app remove o aviso e o preenchimento de preços da demanda anterior.
- Se a transcrição da demanda falhar ou for interrompida, o editor pode usar o material baixado para tentar novamente.
- Se já houver um projeto ligado à demanda, o app oferece abrir o existente. Criar outra ripagem com a mesma VSL passa a exigir uma ação explícita.
- Quando o link da VSL muda no Squad, o cartão avisa e oferece baixar a versão nova.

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
- Botões de etapa iguais aos do site: Iniciar edição (previsão), Corrigir previsão, Enviar p/ revisão, Concluí as alterações e Subir no VTURB, com as mesmas validações e confirmação. A gravação só acontece se a task ainda estiver na etapa mostrada, para não sobrescrever mudanças feitas no site.
- Ajustes → Aparência: novo tema **Squad**, com o visual do Squad Ripagens (fundo com brilhos, cartões de vidro, menu e botões principais em degradê violeta → ciano). Os temas claro e escuro continuam disponíveis; a escolha fica salva no computador e vale para o Painel e a Troca de potes.
- As etiquetas de etapa das demandas usam as cores de status do Squad.

## 3.16.30

- Ajustes tem uma limpeza rápida com conferência dos caches e materiais de projetos antigos. A limpeza mantém os dois projetos mais recentes e verifica novamente se a mídia está em uso antes de movê-la.
- Os projetos exibem o nome automaticamente no formato Produto antigo → Produto novo. A busca visual pode começar enquanto o app transcreve.
- O pitch automático usa o primeiro preço falado. Quando o preço cai numa fala regravada, o app sinaliza que o horário na montagem é aproximado.
- Esta atualização também inclui as melhorias de identificação de produto, busca visual e relatório de uso da 3.16.29.

## 3.16.29

- A identificação do produto antigo funciona igual no Mac e no Windows. Nomes de pessoas (como Ford ou Tom), nacionalidades e lugares não são mais escolhidos como produto, e grafias erradas do mesmo nome são somadas. Quando a escolha não é clara, o app pede confirmação.
- O botão Corrigir nome abre uma caixa no próprio lugar. Digite o nome certo e clique em Buscar com este nome.
- A busca de menções encontra grafias com a vogal trocada pela transcrição, como Soda Pick ou Soda Pique para Soda Peak. Elas aparecem para revisão e só são trocadas depois da sua confirmação.
- No Windows, a busca visual usa mais processos quando há memória livre. O painel mostra quanto tempo falta, medido pela velocidade real do computador.
- O app passa a registrar o uso para melhorar as próximas versões: botões clicados, tempo em cada etapa, duração das tarefas, erros e dados do computador (sistema, processador, memória). Não registra textos das falas, o que você digita, chaves nem caminhos de arquivos. Os administradores veem o resultado em Equipe → Relatório de uso detalhado.

## 3.16.28

- No Windows, o preparo dos takes aguarda quando outro processo bloqueia temporariamente o plano visual. Se o bloqueio persistir, o aviso identifica o arquivo e o último plano salvo é preservado.

## 3.16.27

- A entrega aponta a primeira menção pendente. Revise e trate a fala, volte à montagem ou salve o XML de revisão com a pendência sinalizada.
- A revisão distingue nomes exatos de grafias aproximadas. Na cobertura, preços como $79 ficam separados da quantidade de potes, e cada janela sem encaixe pode ser marcada para ajuste no Premiere.
- A busca visual exibe aparições preliminares e a comparação lado a lado permite conferir a entrada e a saída dos takes.
- Confira o nome previsto do XML antes de salvar e alterne o tema no próprio fluxo.
- Nos novos instaladores, o salvamento do XML usa o transporte HTTP nativo e mostra onde a cópia foi salva.

## 3.16.26

- O botão Abrir espaço e preparar áudio volta a funcionar no app instalado. Use a gravação que já foi importada e aprove o áudio depois de ouvir.

## 3.16.25

- Nas novas otimizações, o app abre espaço automaticamente para falas mais longas e mantém a velocidade natural.
- Se uma gravação já importada exceder a duração da fala, clique em Abrir espaço e preparar áudio para reaproveitá-la sem gastar créditos.
- O título e as três opções iniciais ficam centralizados na área de edição, considerando o menu lateral.

## 3.16.24

- Na entrada, escolha Continuar ripagem, Iniciar ripagem ou Iniciar otimização.
- Na otimização, o app transcreve a segunda metade da VSL e abre os preços em Falas. Informe os valores novos e confira os textos antes de aprovar.
- O corte permanece ao reabrir o projeto. As quantidades dos kits, o nome do produto e o modo de uso são preservados.

## 3.16.23

- O modo de uso reconhece instruções que citam só a marca, grafias alternativas e frequências abreviadas. Preserva referências a objetos como cápsulas de café e gotas de chuva.
- Se a pontuação separar uma instrução do mesmo speaker, o app reúne o trecho para revisão. Quando o recorte de uma menção é ampliado, gravações anteriores ficam no histórico.
- A conferência de texto distingue negações reais de frases de oferta e sinaliza procedimentos sem orientação confirmada antes da geração de áudio.

## 3.16.22

- O modo de uso encontra instruções sem o nome do produto nas sete formas disponíveis. Falas ligadas a estudo, depoimento ou oferta vão para revisão com o contexto original.
- Antes de gerar voz, o app confere se ficou alguma instrução da forma antiga ou se o texto acrescentou uma dose, frequência ou mecanismo sem confirmação.

## 3.16.21

- Em Takes, informe o horário em que o produto é apresentado. O app preserva as cenas anteriores e começa a colocar o pote a partir desse ponto.
- Uma menção encontrada na legenda gravada vira indicação para revisão. Ela não adianta sozinha a entrada do produto nos takes automáticos.

## 3.16.20

- Ao abrir o Ripagem Maker após uma atualização, você vê o que mudou e como usar as novidades.
- Se você pulou versões, o aviso reúne as mudanças desde a versão anterior.

## 3.16.19

- Permite atualizar, após aprovação, o WAV vinculado ao XML da última entrega compatível.
- Mantém a duração e o formato, guarda o WAV anterior no histórico e registra a troca no relatório. A nova gravação também pode ser mantida como arquivo separado.

## 3.16.18

- Confere speakers antes do lote, destaca vozes parecidas e permite corrigir falas selecionadas em conjunto.
- Marca blocos de modo de uso e aparições contínuas de mais de um minuto para revisão em Takes e no XML.
- Apara silêncios nas bordas dos áudios, preserva a gravação anterior no histórico e registra a substituição no relatório do XML.

## 3.16.17

- Reúne o estudo e as falas dependentes na revisão de modo de uso, preservando tempos e speakers.
- Mostra o contexto e o motivo da pendência em Falas e aponta cenas para conferir em Takes.
- Permite gerar apenas os áudios aprovados de modo de uso que ainda faltam.

## 3.16.16

- Refina o tema escuro com superfícies pretas e azul Miami nas ações, seleção e foco.

## 3.16.15

- Adiciona temas Claro e Escuro em Ajustes e guarda a escolha entre telas e sessões.

## 3.16.14

- Adota um tema claro com verde nas ações principais e simplifica o Painel de edição.
- Destaca pendências de speaker e modo de uso e permite alternar entre lista e editor em janelas estreitas.
- Atualiza a ação principal conforme a etapa, destaca a busca na imagem e dá acesso direto a Salvar XML quando o arquivo está pronto.

## 3.16.13

- Detecta resquícios de adesivo e contradições sobre cápsulas ao adaptar modo de uso.
- Converte caixas comerciais em frascos no pitch e FAQ, preservando quantidades, preços e objetos da cena.
- Valida sugestões do Gemini antes de aplicar e sinaliza passagens com transcrição incoerente ou speakers misturados.

## 3.16.12

- Começa a busca visual pelo nome confirmado em Falas e reaproveita quadros ao corrigir o produto.
- Mostra a busca na imagem com nome, progresso e atalho para a conferência em Takes.
- Mostra a importação de áudio na frase, com opção de substituição e preservação da gravação pronta quando o novo arquivo falha.
- Informa o resultado da aprovação em lote e leva à geração ou à escuta conforme os áudios já disponíveis.

## 3.16.11

- Mostra o nome do produto antigo com exemplos da transcrição e pede confirmação nas detecções ambíguas.
- Preserva adaptações confirmadas ao repetir o Gemini e reforça a conferência de alegações do adesivo na troca para cápsulas.
- Permite adaptar uma fala ou todas as pendências na própria ficha e mostra os áudios a gerar e a aprovar.
- Exibe o nome pesquisado em Takes e oferece um atalho para corrigir a identificação.

## 3.16.10

- Oferece um rascunho neutro para instruções de adesivo incompatíveis com a apresentação em cápsulas.

- Mostra quais tarefas adiam a instalação e encerra a tentativa após dois minutos de espera.

## 3.16.9

- Organiza as mídias do XML da Troca de potes em pastas do painel Projeto do Premiere.

## 3.16.8

- Abre a escolha do destino antes de iniciar a cópia para evitar falhas do Electron ao salvar o XML.

## 3.16.7

- Distingue referências a uma rotina diária de instruções de frequência no modo de uso.

## 3.16.6

- Inicia a adaptação dos alertas pelo Gemini direto da fala quando o envio já foi autorizado. Permite tentar novamente sugestões que ficaram pendentes.

## 3.16.5

- Aplica todas as sugestões prontas do Gemini de uma vez para conferência em Falas.

## 3.16.4

- Inicia a leitura visual junto da transcrição e dá destaque à revisão do produto antigo na etapa Takes.
- Envia alertas de modo de uso ao Gemini com autorização do editor e traz as sugestões para conferência antes de gerar voz.

## 3.16.3

- A busca visual tenta quadros vizinhos quando o FFmpeg não consegue extrair um quadro. Os pontos sem leitura ficam indicados para revisão e o restante da busca é salvo.

## 3.16.2

- Ativa o login da equipe no aplicativo para Mac, inclusive em instalações novas.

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
