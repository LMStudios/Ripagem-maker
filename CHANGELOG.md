# Notas de versão

## 3.40.2
- Inclui as mudanças da 3.40.1 e as correções de kits, confirmação de pendências e exportação de XML já preparadas para a equipe.

## 3.40.1
- Task alterada no Squad depois de iniciada: o app acompanha. Se a task virou otimização (ex.: Glucobase marcada como ripagem por engano), a VSL que já tinha começado passa a mexer só nos preços e kits da tabela da task e continua sozinha. O que já tinha sido feito fica guardado na pasta do projeto. Se a VSL ainda estava transcrevendo, ela já termina como otimização.
- Mudanças de produto, tabela de preços e prazo na task também chegam à VSL já iniciada. O que você corrigiu no app e não mudou no Squad continua como você deixou.
- Se a task mudou depois da entrega, ou virou ripagem quando já era otimização, a VSL pede "Recomeçar" em vez de mexer sozinha.

## 3.40.0
- Microlead com link que não baixa: quando o Drive pede login ou bloqueia o download, a tela da ML diz qual vídeo falhou e o motivo, mostra o link de cada vídeo ("Abrir link para baixar") e deixa arrastar ou escolher o vídeo do computador. Com o arquivo escolhido, "Montar microlead" usa ele no lugar do link e entrega o vídeo e o XML como antes. Dá para trocar o arquivo; só o vídeo que falhou precisa ser escolhido.
- Otimização só de preços sem precisar avisar: quando a VSL já fala do produto novo (ex.: VSL MOD do próprio funil, como Erehoney → Erehoney), o app entende que não há produto para trocar. Não pergunta o nome, não troca menções nem modo de uso, e segue só com os preços e kits da task.
- No cartão "Confirme o produto antigo", confirmar o nome do próprio produto novo também vira otimização de preços (antes dava erro de "mesmo nome").

## 3.39.2
- Confirmar kits: quando os kits da VSL são os mesmos da oferta nova, o app troca só os preços diferentes. Se já são iguais, nenhuma fala da oferta é refeita. Antes ele reescrevia as falas e repetia o kit de 2 potes.
- A tela pede "quantos potes", já sugere as quantidades lidas na VSL e avisa quando o preço foi digitado no lugar da quantidade.

## 3.39.1
- Junta a confirmação do nome do produto (3.39.0) com as correções da 3.38.2 à 3.38.6: falas inteiras, rótulo Rosa nos trechos a revisar, whoosh nos light leaks e pendências resolvidas na tela da VSL.
