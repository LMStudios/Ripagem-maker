# Etapa: Áudios em lote + Pente fino

## 1. Ferramenta avulsa "Gerar áudios em lote"
Onde fica: **Ferramentas avulsas → Voz e áudio → Gerar áudios em lote**.

**Como usar**
1. Cole as falas, **uma por linha**. Para escolher o nome do arquivo, comece a linha com `[nome]`, por exemplo `[cta] Clique no botão`.
2. Escolha o serviço (ElevenLabs ou MiniMax) e o modelo. A chave é a mesma de Ajustes.
3. Escolha de onde vem a voz:
   - **ID de voz que já existe**, ou
   - **Clonar automaticamente de uma amostra**: envie um áudio ou vídeo com a voz e confirme que tem autorização para clonar.
4. Autorize o consumo de créditos e clique em **Gerar áudios**.

**O que você recebe**
- Um MP3 numerado por fala (`01_...mp3`, `02_cta.mp3`), com player e botão Baixar.
- Uma caixa de seleção em cada fala, mais "Selecionar todos" e "Selecionar os com erro".
- **Baixar selecionadas (ZIP)**.
- **Refazer selecionadas**: gera nova versão (`_v2`) sem apagar a anterior.
- **Gerar o que falta**: depois de editar a lista, gera só as linhas novas, alteradas ou com erro. O que já tem áudio não é cobrado de novo.
- Se uma fala dá erro, só ela falha. O resto do lote continua.
- O clone é criado uma vez e reaproveitado nas próximas rodadas. Há a opção de excluí-lo da sua conta ao terminar.
- Ao recarregar a página, a lista e os resultados voltam.

**Limites**
- 300 falas por vez.
- Tamanho de cada fala: até 5.000 caracteres (3.000 no `eleven_v3`).
- A amostra é cortada em 3 minutos. O MiniMax exige pelo menos 10 s de amostra.

**Atenção:** testei com o serviço de voz simulado. Ainda **não** testei com chave real do ElevenLabs ou do MiniMax.

## 2. Pente fino: algoritmo de varredura
Arquivo: `qa/pente_fino.py`.

**Rápido (3 s):**

```bash
python3 qa/pente_fino.py
```

**Completo, com as telas:**

```bash
python3 qa/pente_fino.py --telas
```

O que ele verifica:

| # | Verificação | O que pega |
|---|---|---|
| 1 | python-sintaxe | arquivo Python que não abre |
| 2 | python-nomes | variável ou função usada sem existir (erro só na hora em que roda) |
| 3 | js-sintaxe | tela que nem carrega |
| 4 | html-scripts | script incluído que não existe ou que está repetido |
| 5 | rotas | botão que chama um endereço do servidor que não existe |
| 6 | acoes-troca | ação da troca de potes que o servidor não conhece |
| 7 | ids-html | id repetido na mesma página |
| 8 | ids-orfaos | código procurando um elemento que nunca é criado |
| 9 | segredos-em-jobs | chave de API que iria parar em arquivo |
| 10 | dados-sem-escape | texto do roteiro com `<` ou `&` quebrando a tela |
| 11 | telas | abre todas as telas e as 7 etapas do fluxo num projeto de exemplo e coleta erros de JavaScript, arquivos que faltam, erros do servidor e texto que vira HTML |

- **Prova de que funciona:** plantei 12 defeitos numa cópia do projeto e a versão final pegou todos.
- A parte rápida também roda **junto com os testes**. Se alguém quebrar algo desse tipo, os testes falham.

## 3. O que o pente fino e a revisão encontraram e já corrigi
**Pente fino:**
1. Nome do speaker aparecia sem escape no fatiador.
2. Reabrir projeto incompleto mostrava erro técnico. Agora diz qual arquivo falta.

**Revisão independente do código da sessão:**

3. **Áudios em lote, mudar de modelo ou inserir uma linha no topo:** sobrescrevia um áudio já gerado e o tirava da lista. Agora as falas são reconhecidas pelo texto, e nada é sobrescrito: vira `_v2`.
4. **"Gerar áudios" de novo:** gerava e cobrava o lote inteiro. Agora gera só o que falta.
5. **Clone que exige verificação no ElevenLabs:**
   - era apagado justamente quando a mensagem pedia para verificá-lo;
   - era reaproveitado sem estar verificado.
   
   Agora ele fica na conta, o ID aparece na mensagem e o clone não é reaproveitado até ser verificado.
6. **Usar um ID de voz por uma rodada:** fazia o app esquecer o clone anterior, e voltar para clonagem gerava outro clone (outro custo). Agora o clone continua lembrado.
7. **Pedir "Refazer" com uma geração em andamento:** o pedido era ignorado em silêncio. Agora aparece o aviso para aguardar.
8. **"Refazer selecionadas" depois de editar a lista:** podia refazer a fala errada. Agora a fala é localizada pelo texto.
9. **Relatório do modo de uso:** dizia "Ainda há pendências" por frases que não entram na entrega. Agora só conta as selecionadas.
10. **Bloqueio do XML por modo de uso:** não tinha botão para resolver. Agora aparece "Abrir a conferência do modo de uso".

## O que ainda dá para melhorar
- Testar o lote com chave real e uma amostra de voz de verdade.
- O `--telas` usa um projeto de exemplo criado e apagado por ele mesmo. Seus projetos reais não são abertos nem alterados. Rode-o antes de cada versão nova.
- Trocar as janelas de `prompt()` (descartar com motivo, justificar) por campos na própria tela.
