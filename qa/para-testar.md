# Para testar nas máquinas da equipe

O que não deu para testar no desenvolvimento: placa de vídeo real, chaves reais, sites de terceiros, Windows de um editor.
Cada PR acrescenta aqui uma seção com a versão. Quem testar marca o item com `[x]`, a data e o nome, ou descreve o que aconteceu.
Use **Relatar problema** (Mais ferramentas, na tela da VSL) para mandar o que der errado.

## 3.43.0
- [ ] Chave paga do Google em Ajustes, em "Google · cenas parecidas (pago)": **Testar conexão** responde que está certa e não gera nada.
- [ ] VSL real com uma pessoa segurando o produto antigo: em Takes, **Criar cena parecida**, "Pessoa parecida", uma foto nítida do produto novo. Confira na imagem o rótulo, a tampa, a cor e os dedos. Anote quantas imagens foram precisas.
- [ ] A mesma cena em vídeo: assista até o fim, aprove e confira na prévia e no XML do Premiere se ela entra só naquele trecho, acima dos takes.
- [ ] Compare o gasto mostrado na janela com o consumo no Google AI Studio.
- [ ] Windows: gere uma imagem e um vídeo, aprove e use **Guardar na pasta de takes**.

## 3.42.0
- [ ] Windows com placa de vídeo: abra uma VSL e espere a leitura da imagem. Em Ajustes aparece se a leitura usa a placa ou o processador, e o app continua respondendo.
- [ ] VSL inteira, do link ao XML, com troca de modo de uso e a chave do Gemini: ouça as falas adaptadas e confira se nenhuma fala de concorrente ou remédio mudou.
- [ ] Mesma VSL sem a chave do Gemini: o app para no modo de uso e mostra as falas para adaptar.
- [ ] Duas VSLs com a mesma pessoa: na segunda, a voz aparece como "voz já usada em" e nenhum clone novo é criado no ElevenLabs. Ouça antes de entregar.
- [ ] Voz que o ElevenLabs pede para verificar: a voz fica escolhida, e depois da verificação a VSL continua.

## 3.41.0
- [ ] VSL com troca de modo de uso (ex.: adesivo → conta-gotas) no piloto automático, com a chave do Gemini em Ajustes: as falas de modo de uso são adaptadas e confirmadas sozinhas. Se sobrar alguma, a tela diz quantas faltam.
- [ ] Na tela de uma VSL já transcrita, abra **Produto**: aparece o nome do produto antigo, quantas vezes a transcrição escreveu e as outras grafias. Corrija o nome (ex.: GLPro) e clique em **Confirmar e buscar**: as frases são buscadas de novo.

## 3.40.1
- [ ] Inicie uma task de ripagem do Squad e, com a VSL já começada, mude a task para otimização no Squad. Em até 1 minuto, com o app aberto, a VSL mostra "No Squad esta task virou otimização" e segue só com os preços da tabela da task.

## 3.40.0
- [ ] Task de ML com link do Drive sem acesso público: a tela diz qual vídeo falhou e mostra "Abrir link para baixar". Baixe pelo navegador, arraste o vídeo no quadro dele e clique em **Montar microlead**: sai o vídeo e o XML.
- [ ] Task de ripagem de uma VSL MOD do próprio funil (o vídeo já fala do produto novo, ex.: Erehoney): depois da transcrição, não aparece o cartão do nome nem a troca de modo de uso; só os preços e kits mudam.

## 3.39.0
- [ ] VSL real de uma task sem o nome do produto antigo: depois da transcrição, a VSL aparece em "Hoje" com "Confirmar nome" e nada foi buscado ainda. O cartão mostra o nome ouvido, as grafias da transcrição marcadas e até 3 frases. Corrija o nome (ex.: Arigami → Eregummy) e clique em **Confirmar e buscar**: as frases aparecem, incluindo as escritas do jeito errado, e a ripagem automática continua sozinha.
- [ ] Task do Squad com o nome certo e transcrição batendo: nenhuma pergunta, segue como antes.
- [ ] Feche o app com o cartão aberto e abra de novo: o mesmo cartão volta na tela da VSL e no fluxo manual.
- [ ] "Preparar sozinho" ligado, task sem o nome: para no cartão do nome. Depois da confirmação, ainda para antes das vozes com "Gerar vozes e continuar".

## 3.31.1
- [ ] VSL que parou com "Falha no serviço de voz (HTTP 400 · voice_sample_too_short)": depois de atualizar, clique em Tentar novamente. A tela pede a voz do speaker, mostra o motivo e a voz recusada. Cole o ID de outra voz de My Voices: só a fala que faltava é gerada e a VSL continua.

## 3.31.0
- [ ] Tela inicial → uma demanda sem modo de uso na task: antes de transcrever, aparece "O produto novo tem outra forma ou outro modo de uso?". Com Sim (ex.: conta-gotas → cápsulas), as frases de uso aparecem para conferir antes das falas.
- [ ] Recebidas do Squad → **Iniciar edição** numa task de ripagem: pergunta o modo de uso, transcreve e, no fim, mostra **Envie a previsão ao Squad** com as menções contadas. Ao enviar, a task vira Em edição no site do Squad.
- [ ] Página Demandas do Squad → **Iniciar edição** numa task de ripagem: abre a tela da VSL, sem pedir a previsão antes.
- [ ] Recomeçar do zero uma VSL já feita: o app pergunta se reaproveita a transcrição; com Reaproveitar, não aparece "Transcrevendo" do AssemblyAI e a leitura da imagem não recomeça do zero.
- [ ] Windows com NVIDIA, VSL no piloto automático: no Gerenciador de Tarefas, a "Codificação de vídeo" da GPU sobe enquanto os takes são preparados, e o processador fica mais livre que na 3.30.7.
- [ ] Windows (instalador novo): uns 2 minutos depois de abrir, Ajustes → "Leitura da imagem com a placa de vídeo" mostra o resultado do teste (ligada, ou o motivo).

## 3.30.7
- [ ] Mais ferramentas → **Relatar problema** numa VSL parada: o texto foi copiado, sem chaves e sem caminhos de pasta.
- [ ] Equipe → Relatórios → **O que se repetiu nesta semana** abre o relatório na seção "O que se repete, por versão" (só administradores).
- [ ] No Mac, envie um vídeo grande no campo de foto do Avatar (HeyGen): aparece "Envie uma foto…", não erro de rede.

## 3.30.6
- [ ] Windows com placa NVIDIA: Ajustes → Aparência e fluxo → **Ativar placa de vídeo**. Baixa ~1 GB, testa e mostra "Pronto". Uma VSL transcrita localmente depois disso sai mais rápida, e o processador fica livre.
- [ ] Windows sem NVIDIA (vídeo Intel/AMD): o bloco explica que a placa não é aceita; a transcrição local não trava os outros programas.
- [ ] Salvar uma chave nova da ElevenLabs em Ajustes → Integrações com uma VSL parada por "chave inválida": a VSL continua sozinha.
- [ ] VSL EREGUMMY (ou outra com o nome transcrito de outro jeito): os takes são preparados sem parar em "Não localizei a primeira menção".
- [ ] Squad → Previsão da task: o campo de menções vem preenchido; sem transcrição, **Transcrever e contar pelo app** preenche quando termina.
