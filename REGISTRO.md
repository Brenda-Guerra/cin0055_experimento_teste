# Registro do teste

**Experimento:** A casa que se gera em volta de você, um mod de The Sims 4 com NPCs generativos (tema 11, NPCs generativos e mundos vivos, CIN0055 2026.2).
**Teste com a turma:** 05/11/2026.

Durante o teste, a turma mandava mensagens a um grupo do Telegram no formato `Nome: mensagem`. Um bot entregava as mensagens ao Gemini, que decidia o que cada morador fazia e sentia. O mod executava essas decisões no jogo.

Na versão final, o grupo do Telegram deu lugar a uma página com a foto de cada morador. Quem assiste a uma live do jogo também pode mandar mensagens pelo chat da Twitch.

## 1. O que a turma fez que eu não esperava

**A turma escreveu mensagens longas.** Eu esperava frases curtas, como recados. Muitas mensagens contavam uma história inteira. O bot cortava tudo depois de 280 caracteres e não avisava. O Sim reagia a meia mensagem, e quem escreveu não sabia que o resto tinha se perdido.

**A turma quis falar com vários Sims de uma vez.** O formato `Nome: mensagem` só endereça um morador. Contar um boato para dois Sims, ou anunciar algo para a casa toda, exigia repetir a mensagem para cada um.

**A turma insistiu nos mesmos conflitos.** As provocações se repetiam contra os mesmos moradores. O mod tinha sido feito para a raiva crescer a cada reincidência, e ela cresceu: a emoção ficou travada no nível máximo, e **dois Sims morreram de raiva**. No The Sims 4, ficar furioso por muito tempo mata. Eu não tinha previsto isso.

**A partir de certo momento, o bot parou de responder.** Ele continuou reagindo às mensagens com 👀, mas parou de gerar ações no jogo, sem nenhum aviso no grupo. Para a turma, os Sims simplesmente pararam.

**Não dava para saber o que tinha acontecido de verdade.** O diário de cada Sim é escrito antes de o jogo executar a ação. Várias ações não aconteceram, e o diário as contava mesmo assim. A turma não tinha como distinguir o que o Sim *quis* fazer do que ele *fez*.

**Os moradores se desencontravam e ficavam parados.** Quando dois Sims tinham reações diferentes na mesma rodada, um ia procurar o outro para conversar enquanto o outro ia dormir. A conversa nunca começava, e os dois ficavam parados. Às vezes um Sim também ficava sem ação por várias rodadas.

## 2. O que mudei por causa disso

| O que aconteceu | O que mudei |
|---|---|
| Mensagens longas cortadas sem aviso | O limite passou de 280 para 1000 caracteres. Se alguém passar disso, a página avisa quanto o Sim ouviu. |
| Querer falar com vários Sims | A entrada saiu do grupo do Telegram e foi para uma **página com o retrato de cada Sim gerado**. A pessoa toca no retrato de um Sim para mandar a mensagem para ele, ou seleciona vários (ou todos) para a mesma mensagem chegar a cada um. Cada Sim sabe que a mensagem também foi para os outros. |
| Sims mortos de raiva | A emoção que o mod põe vale só para uma rodada: cada comando novo apaga a anterior, e ela também some sozinha depois de 4 minutos. As emoções que matam no nível máximo (raiva, vergonha, riso, energia) ficam no máximo no nível 2. Um vigia derruba o nível máximo a cada 3 segundos, mesmo quando ele vem do próprio jogo, e avisa na página. A morte fica desligada no jogo enquanto o experimento roda. A IA passou a saber que emoções esfriam. |
| Bot parou sem aviso | Quando as rodadas param (cota, erros seguidos, erro inesperado), a página avisa com o motivo, e avisa de novo quando volta. A gravação de arquivos entre o servidor e o jogo passou a tentar de novo quando o arquivo está em uso no Windows, uma causa provável da parada. Além disso, o servidor agora pode recorrer a outras IAs quando uma cai (ver abaixo). |
| Não saber o que aconteceu no jogo | Alguns segundos depois do diário, a página mostra o que de fato aconteceu: "✅ Joao discutiu com Nayara", "❌ Pedro não conseguiu abraçar Lia: o outro estava ocupado". A IA também recebe esse resultado e não finge que uma ação falha aconteceu. |
| Interações que não aconteciam | Corrigi as causas encontradas nos logs. Os Sims gerados nunca tinham se conhecido no jogo, e o jogo recusa interações maldosas entre estranhos. Agora o mod apresenta todos uns aos outros e põe as barras de amizade e romance que a geração definiu. Também troquei as interações de "discutir", que não existiam no jogo, e criei uma reserva para quando todas as opções de uma ação falham. |
| Sims desencontrados e parados | Quem vai ser procurado por alguém na mesma rodada espera a conversa acontecer antes de ir dormir ou tomar banho. Se a conversa não começa, o outro Sim também puxa conversa. A IA passou a ser instruída a fazer quem vai ser procurado reagir a quem veio falar com ele. |

### O que mudou depois, nos testes de preparação da versão final

| O que aconteceu | O que mudei |
|---|---|
| A página precisava da foto de cada Sim | A página mostra os retratos que o **próprio jogo** desenha, os mesmos da barra da família. Eles ficam num arquivo de cache do jogo (`localthumbcache.package`), e o servidor descobriu como achar ali o retrato de cada Sim. |
| O jogo só grava o retrato de um Sim novo quando é fechado | Testei salvar o jogo, mostrar notificações com o rosto de cada Sim, ler a memória do jogo e fotografar pela câmera. Nada trazia o retrato na hora. A solução foi recortar o retrato da **barra da família na tela do jogo** enquanto o arquivo não tem a imagem. Quando o jogo é reaberto, o retrato do arquivo, mais nítido, entra no lugar sozinho. |
| Famílias antigas continuavam na casa | Ao reabrir um save anterior, voltavam Sims que o mod já tinha removido, e a família nova não cabia no limite de 8. Agora, ao gerar, só o Sim do jogador fica. Os outros saem, junto com os relacionamentos que tinham com ele. A página só mostra quem está de fato no jogo. |
| O Gemini gratuito ficou instável | Nos testes seguintes, o Gemini respondia quase sempre com sobrecarga (erro 503). O servidor passou a aceitar **várias IAs, numa ordem de prioridade** definida no `.env` (`IA_ORDEM`): Claude e GPT (pagas, opcionais), Gemini e Groq (gratuitas). Se a primeira cai, a seguinte responde, e todas devolvem o mesmo formato de decisão. |
| Era preciso ligar o mod à mão (`npcgen.auto`) | O mod liga sozinho quando o lote termina de carregar. `npcgen.auto` agora serve para desligar, e a escolha fica guardada. |
| Quem conduz precisava de uma senha e de vários passos | Ao ligar, o servidor abre sozinho a página de quem conduz (`/admin`) no navegador. Ela não pede senha no computador do jogo, mas pede para quem vem pelo link público. Ali ficam o QR code da turma, o botão de gerar família, os retratos e a situação de tudo. |
| Novo público: quem assiste a uma live | Criei um **bot do chat da Twitch**. Quem está no chat escreve `!sims Ana: mensagem`, `!sims Ana, Rui: ...` ou `!sims todos: ...`, e a mensagem entra pelo mesmo caminho da página: mesmo filtro, mesmo limite por pessoa, mesma fila. O bot confirma no chat ("✅ Ana recebeu") e, se configurado, também posta os diários e o que aconteceu no jogo. |

### Os arquivos da versão final

**Novos:**

| Arquivo | O que faz |
|---|---|
| `servidor.py` | O programa principal (`python servidor.py`). Serve a página da turma e a de quem conduz, recebe as mensagens (da página e da Twitch), roda as rodadas da IA e acompanha o que o jogo informa. |
| `pagina/index.html` | A página da turma. Tem os retratos dos moradores para escolher a quem mandar, a ficha de cada um (traços, aspiração, laços) e o feed ao vivo com as mensagens, os diários com a emoção de cada Sim e o que aconteceu no jogo. |
| `pagina/admin.html` | A página de quem conduz. Tem o link e o QR code da turma, o botão de gerar família, os retratos com a origem de cada um, o aviso quando algo para e a situação do jogo, das IAs, da cota e da Twitch. |
| `tunel.py` | Abre um link público gratuito (Cloudflare) para a página funcionar em qualquer rede, inclusive 4G. |
| `fotos.py` | Mantém os retratos da página atualizados: lê o cache do jogo, recorta da barra quando falta alguém e, como reserva, fotografa pela câmera do jogo. |
| `retratos.py` | Lê o arquivo de cache de imagens do jogo e acha o retrato de cada Sim. Também roda sozinho, como diagnóstico. |
| `barra.py` | Recorta da barra da família, na tela do jogo, o retrato de quem ainda não está no cache. Para isso, reconhece um Sim que já tem retrato e usa a ordem da família para saber de quem é cada quadradinho. |
| `memoria.py` | Diagnóstico que procurou os retratos na memória do jogo. O teste mostrou que eles não ficam lá como imagem, então a leitura fica desligada. O arquivo continua no projeto como registro da tentativa. |
| `reservas.py` | Fala com as outras IAs além do Gemini: Claude, GPT, Groq e qualquer outra compatível. Lê a ordem de prioridade do `.env`, encolhe o pedido quando a IA gratuita tem limite de tamanho e confere se a resposta veio no formato certo. |
| `twitch.py` | O bot do chat da Twitch. Lê o chat da live e entrega os comandos `!sims` aos Sims pelo mesmo caminho da página. Responde no chat e faz o próprio login, por um código digitado em twitch.tv/activate. |
| `instalar_mod.py` | Empacota o mod e o instala na pasta de mods do jogo sempre que ele muda. |

**Alterados:**

| Arquivo | O que mudou |
|---|---|
| `mod-npcgen/npcgen.py` (o mod) | Proteção contra morte por emoção, espera entre Sims que vão conversar, resultado de cada ação para a página, notificação com o rosto de cada morador novo, ordem da família para os retratos. Também liga sozinho ao carregar o lote e limpa a família ao gerar. |
| `cerebro.py` | Pergunta às IAs na ordem do `IA_ORDEM` e pula o Gemini por alguns minutos quando ele está fora. Se o filtro de segurança do Gemini barrar uma mensagem, não repassa para outra IA. |
| `motor.py` | Mensagens para vários Sims ao mesmo tempo e aviso com o motivo quando as rodadas param. |
| `mundo.py` | Leitura e gravação dos arquivos de troca com o jogo, tentando de novo quando o Windows está com o arquivo em uso. |
| `bot.py` | O modo antigo pelo Telegram continua no projeto, com as mesmas correções, mas não é mais o caminho principal. |

## 3. O que decidi não mudar, e por quê

**O experimento continua funcionando sem gastar nada.** O Gemini e o Groq são gratuitos, e com eles o projeto roda inteiro. Claude e GPT entraram só como opção no `.env`, para quem quiser mais estabilidade no dia da apresentação. Pelos preços de hoje, uma aula custaria centavos. Qualquer pessoa continua podendo instalar e repetir o experimento sem pagar.

**Continua sendo uma chamada à IA por rodada para todos os Sims.** Uma chamada por Sim multiplicaria o gasto de cota. Além disso, é decidir todos juntos que permite aos moradores se coordenarem: um provoca, o outro responde na mesma rodada.

**O diário continua sendo escrito antes de o jogo executar.** O diário é a intenção do Sim, e esperar o jogo atrasaria tudo. Em vez de mudar isso, acrescentei o resultado real logo depois. A diferença entre o que o Sim quis e o que o jogo deixou fazer virou parte do que dá para observar.

**O conflito continua.** A raiva, a vergonha e a escalada a cada reincidência ficaram. Limitei o nível e desliguei a morte, mas tirar o conflito tiraria justamente o que o experimento observa: se os moradores guardam rancor, se tomam partido, se a família se divide.

**O filtro de conteúdo adulto continua,** mesmo barrando algumas mensagens inocentes. O teste é com a turma inteira e a casa é para todas as idades. Ele vale também para o chat da Twitch, que é aberto a qualquer pessoa.

**Os laços continuam só nas barras de relacionamento.** O mod não cria casamento, namoro oficial nem árvore genealógica. Mexer nessas estruturas do jogo arrisca corromper o save, e as barras já bastam para os Sims agirem como amigos, inimigos ou ex.

**O Sim do jogador continua morando na casa.** O jogo exige pelo menos um Sim na família controlada. Em vez de esconder esse Sim, ele virou o Sim inicial: a casa é gerada em volta dele, no lote em que ele está.

**Gerar uma casa nova continua sendo só de quem conduz.** Se a turma, ou o chat da Twitch, pudesse trocar a casa, uma história seria apagada no meio, e cada geração gasta cota.

**Os retratos continuam vindo do próprio jogo.** A foto pela câmera do jogo ficou como reserva, mas saía com cenário, porta e móveis na frente do Sim. Preferi o recorte da barra, que é o mesmo desenho que o jogo mostra, mesmo menos nítido, até o retrato do arquivo chegar.

---

**A pergunta mudou:** deixou de ser se os moradores agem como família ou como figurantes. Eles formaram laços, guardaram rancor e espalharam boatos entre si. A pergunta passou a ser quem manda nessa família: a história que a IA escreve, ou as regras do jogo que a executa. A IA mandava os Sims brigarem, e o jogo recusava porque eles nunca tinham se conhecido. A IA mandava raiva, e o jogo transformava em morte.
