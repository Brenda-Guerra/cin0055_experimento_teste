# A casa que se gera em volta de você: NPCs generativos no The Sims 4

A turma abre uma página no celular, toca na foto de um ou mais Sims e manda
uma mensagem (um segredo, um boato, uma novidade). Uma IA (Gemini, plano
gratuito) decide o que cada Sim faz e sente, guarda a memória de cada um e
escreve um diário. Um mod do The Sims 4 executa as ações no jogo, e a página
mostra ao vivo o diário e o que de fato aconteceu no jogo.

```
página (celular) ──► servidor.py ──► motor.py (junta mensagens, rodadas, cota)
      ▲                  │              │
      │ feed ao vivo     │              ├─► cerebro.py ──► Gemini (1 chamada por rodada, para todos os Sims)
      └──────────────────┘              │
                                        └─► mundo.py ──► troca/comandos.json ──► mod do The Sims 4
                                                     ◄── troca/estado.json   ◄── (o que aconteceu no jogo)
fotos.py + retratos.py ◄── localthumbcache.package (os retratos que o próprio jogo desenha) ──► foto na página
```

## Como a turma usa

1. Abre o link (ou o QR code) que quem conduz mostra no telão.
2. Diz o próprio nome (uma vez só; os Sims sabem quem mandou cada mensagem).
3. Toca na foto de um Sim, de vários, ou em **Todos os moradores**. Um
   plumbob verde aparece em cima de quem vai receber.
4. Escreve e envia. Cada pessoa pode mandar uma mensagem a cada 30 segundos.

Na página, "Na casa agora" mostra tudo em ordem, do mais novo para o mais
antigo: as mensagens da turma, o diário de cada Sim (com a emoção dele) e
**No jogo**, com o que de fato aconteceu (✅ feito, ❌ não conseguiu e o
motivo). O botão **i** em cada Sim mostra a ficha dele: traços,
aspiração, emprego e os laços com os outros moradores.

## Instalação

1. **Chave do Gemini.** Em [aistudio.google.com](https://aistudio.google.com),
   clique em *Get API key*. A cota é **por projeto**: crie um projeto só
   para o dia do teste, para não gastar a cota testando.
2. **Link público.** Instale o cloudflared (gratuito, sem conta):
   `winget install --id Cloudflare.cloudflared`.
3. **Instalar e configurar:**
   ```
   pip install -r requirements.txt
   copy .env.exemplo .env      (no Linux/Mac: cp .env.exemplo .env)
   ```
   Preencha no `.env` a chave de pelo menos uma IA: `GEMINI_API_KEY`
   (gratuita), `ANTHROPIC_API_KEY` ou `OPENAI_API_KEY` (pagas, mais estáveis),
   e `GROQ_API_KEY` (gratuita, reserva). A ordem fica em `IA_ORDEM`.
4. **Testar a IA sem a página:** `python testar_sem_telegram.py`
5. **Ligar** (com o jogo fechado na primeira vez): `python servidor.py`.
   Ao iniciar, o servidor:
   - empacota o mod da pasta `mod-npcgen/` (com o Python 3.7) e instala em
     `Mods/npcgen/` do jogo, **só se o `npcgen.py` mudou**. O jogo só carrega
     a versão nova quando é reiniciado. Se não achar a pasta Mods, preencha
     `SIMS_MODS` no `.env`; se não achar o Python 3.7, preencha `PYTHON37`;
   - usa como pasta de troca a `Mods/npcgen/troca` (a não ser que
     `PASTA_TROCA` esteja preenchida);
   - abre o link público e mostra no terminal os endereços da página;
   - abre a página `/admin` no navegador (`ABRIR_ADMIN=0` no `.env` desliga).
6. **No jogo:** é só abrir o lote com o seu Sim. Quando o carregamento
   termina, o mod liga o automático sozinho (aparece a notificação "npcgen
   ligado") e desliga a morte enquanto roda. Para desligar, digite
   `npcgen.auto` no console (Ctrl+Shift+C): ele fica desligado, mesmo ao
   reabrir o jogo, até você digitar `npcgen.auto` de novo.
7. **Quem conduz:** a página `http://localhost:8080/admin` abre sozinha
   quando o servidor liga, sem senha (só neste computador: pelo link público
   ou pelo Wi-Fi ela pede a `ADMIN_SENHA`, e sem senha no `.env` não abre de
   fora). Ali estão o link e o QR code da turma, o botão **Gerar
   família nova** (os moradores são criados em volta do seu Sim, no lote
   aberto) e a situação de tudo (problemas, cota, modelo, fotos).

### Retratos dos Sims

A página mostra os retratos que o **próprio jogo** desenha (os mesmos da
barra da família e das notificações). O jogo guarda esses retratos no
arquivo `localthumbcache.package`, na pasta de documentos do The Sims 4
(ao lado de `Mods`). O servidor:

- acha esse arquivo sozinho (dois níveis acima da pasta de troca);
- usa o índice interno do arquivo (recurso `0xB93A9915`) para saber de qual
  Sim é cada imagem: cada registro traz a chave da imagem e, logo antes, o
  número do Sim, que o mod grava em `troca/jogo.json`;
- escolhe o melhor retrato de cada morador (o busto maior, numa pose
  neutra, sem o brilho colorido de destaque) e aplica a transparência
  guardada no próprio JPEG (segmento `ALFA`);
- relê o arquivo quando ele muda, e a página troca a foto sozinha.

**Sims recém-criados: retrato recortado da barra da família.** O jogo
desenha o retrato assim que o Sim chega (barra da família, relacionamentos),
mas só grava no `localthumbcache.package` quando é fechado. Enquanto falta o
retrato de alguém, a cada 10 s, se o jogo estiver na frente da tela no modo
ao vivo, o servidor (`barra.py`):

1. tira um print só da janela do jogo, mesmo com outra janela na frente
   (jogo em modo janela ou "tela cheia em janela"; minimizado não dá);
2. acha na barra um Sim que já tem retrato no arquivo (o seu Sim), comparando
   o rosto do arquivo com o print em vários tamanhos. O retrato grande do Sim
   selecionado, no canto, é ignorado: na barra o rosto tem vizinhos parecidos;
3. mede o tamanho e o espaçamento dos quadradinhos e recorta o de cada Sim
   que falta. A barra **não** segue a ordem da família: ela vai do mais velho
   para o mais novo (idoso, adultos, jovens adultos...; entre os da mesma
   idade, a ordem da família). A idade vem de `troca/jogo.json` (mod novo),
   do seu Sim ou do `casa.json`;
4. antes de salvar, confere com um "rosto médio" (a média dos rostos do
   arquivo) se há um Sim em cada quadradinho previsto e se nenhuma outra
   posição da fileira teria mais rostos. Se não bater, não recorta nada e
   explica o motivo em `/admin` e em `retratos_diagnostico/barra.png`.

Quando o jogo for reaberto, o retrato do arquivo (melhor) substitui o
recorte sozinho. Cada tentativa salva `retratos_diagnostico/barra.png` com os
quadrados achados. `RETRATOS_DA_BARRA=0` desliga.

A foto pela câmera ficou como reserva (botão **Câmera** em `/admin`), mas
sai com o cenário de fundo.

Para investigar o arquivo à mão: `python retratos.py` (salva os retratos de
cada morador em `retratos_diagnostico/retratos/`).

### Modo antigo pelo Telegram

O `bot.py` continua no projeto: `pip install "python-telegram-bot[job-queue]"`,
preencha `TELEGRAM_TOKEN`, `GRUPO_ID` e `ADMIN_ID` e rode `python bot.py`.
No grupo, a mensagem começa pelo nome do Sim (`Ana: o Davi largou a
faculdade`), e quem conduz gera a casa com `/gerar`.

## Chat da Twitch (opcional)

Quem assiste a live também pode mandar mensagens, pelo chat:

```
!sims Ana: o Davi largou a faculdade
!sims Ana, Rui: ...      (mais de um Sim)
!sims todos: ...         (a casa inteira)
!sims                    (o bot explica e diz quem mora na casa)
```

A mensagem entra pelo mesmo caminho da página: mesmo filtro, mesmo limite
por pessoa, mesma fila, e aparece no feed com "(chat da Twitch)". O bot
(`twitch.py`) lê o chat pelo EventSub da Twitch, num WebSocket que o próprio
servidor abre (não precisa de link público), e responde no chat
(`TWITCH_POSTAR`: `confirmacoes`, `tudo` ou `nada`).

Para ligar:

1. Em [dev.twitch.tv/console](https://dev.twitch.tv/console), registre um
   aplicativo: categoria **Chat Bot**, tipo de cliente **Público**, URL de
   redirecionamento `http://localhost` (não é usada).
2. No `.env`: `TWITCH_CLIENT_ID` (o ID do cliente do aplicativo) e
   `TWITCH_CANAL` (o canal da live).
3. Ligue o servidor. Na primeira vez ele abre `twitch.tv/activate` e mostra
   um código no terminal e no `/admin`: entre na conta que vai ser o bot (a
   sua ou uma só para isso) e digite o código. O token fica em
   `dados/twitch_token.json` e é renovado sozinho.
4. Se o bot não for a conta do canal, faça dele moderador (`/mod nome_do_bot`
   no chat): conta comum só pode mandar 1 mensagem por segundo.

`TWITCH_QUEM` limita quem pode mandar (`todos`, `inscritos`, `vips`,
`moderadores`). Lembre que a live tem alguns segundos de atraso.

## Filtro de conteúdo (+18 e palavrões)

Três camadas:

1. **No servidor, antes da IA:** mensagens (e nomes) com palavras de
   `palavras_bloqueadas.txt` são recusadas. A página mostra "🙈 Mensagem
   barrada pelo filtro" e o texto não é guardado (o log registra só que
   houve um bloqueio). O filtro pega acento, letra repetida
   (`seeexo`), número no lugar de letra (`s3x0`) e letra separada (`s e x o`).
   Para ajustar, edite o arquivo e reinicie o servidor.
2. **No Gemini:** filtro de segurança no nível mais rígido para conteúdo
   sexual. Se ele barrar uma rodada, as mensagens daquela rodada são
   apagadas da memória dos Sims, para não travar as rodadas seguintes.
3. **Na resposta:** uma decisão cuja fala, diário ou opinião contenha
   palavra bloqueada é descartada antes de ir para a página ou para o jogo.

Verbos marcados com `~` na lista são barrados em todas as conjugações
(`~transar` pega "transamos", "transando", "transei"...), sem pegar palavras
parecidas como "transporte", "trânsito" ou "trans". Toda palavra da lista
também é barrada no plural.

Falsos positivos conhecidos (raros, aceitos): "pau de selfie", "entrou em
transe", "que gozado" e "gozo de férias". Palavras que davam falso positivo
demais ("rola", "pelada", "comer", "chupar", "meter") ficaram de fora.

## Cota gratuita

No plano gratuito do Gemini, os modelos Flash-Lite aguentam bem mais
chamadas por dia do que os Flash. Por isso o servidor nunca chama a IA a cada
mensagem (uma mensagem para "todos" também conta como uma rodada só):

- a cada `RODADA_SEGUNDOS` (30 s), se chegou mensagem, faz **uma** chamada
  que decide todos os Sims;
- sem mensagens, os Sims agem sozinhos a cada `OCIOSO_SEGUNDOS` (120 s);
- cada pessoa manda no máximo uma mensagem a cada `INTERVALO_POR_PESSOA`;
- `LIMITE_DIARIO` é um freio: o servidor para de chamar a IA ao chegar nele
  (a página avisa "⏸️ Os Sims pararam" com o motivo).
  A contagem zera à meia-noite do horário do Pacífico, como a do Google.

25 minutos de teste gastam no máximo umas 50 chamadas.

**Ordem das IAs (`IA_ORDEM`).** O servidor tenta as IAs na ordem de
`IA_ORDEM` no `.env`, uma lista (`claude,gemini,groq`) ou um array JSON
(`["claude", "gemini", "groq"]`). Nomes: `claude` (Claude Haiku 5.5, pago,
`ANTHROPIC_API_KEY`), `openai` (GPT-5.4 nano, pago, `OPENAI_API_KEY`),
`gemini`, `groq` e `outra`. A primeira que responder vale; as seguintes só
entram se a anterior falhar. IAs sem chave são puladas, e as que ficarem de
fora da lista não são usadas. Se o Gemini estiver instável, é só mandá-lo
para o fim da lista e reiniciar. O `/admin` mostra a ordem e quem respondeu.
O Claude responde pela "ferramenta" `responder`, cujo formato é o mesmo JSON
do Gemini; o GPT, pelo formato estrito de JSON. Uma aula de 25 min (~50
rodadas e 2 famílias) sai por uns US$ 0,10 no Haiku 5.5 (estimativa).
Defina um limite de gasto no painel do serviço pago.

Se o modelo principal estiver sobrecarregado, o servidor tenta sozinho os
outros modelos gratuitos da sua chave (`GEMINI_RESERVAS`). Se **todos** os
modelos do Gemini caírem, ele pergunta a uma IA de reserva (`reservas.py`):
o Groq, de graça e sem cartão, com `GROQ_API_KEY` no `.env` (chave em
console.groq.com/keys), ou qualquer outra com API no formato da OpenAI
(`OUTRA_IA_URL`, `OUTRA_IA_CHAVE`, `OUTRA_IA_MODELOS`). Ela recebe as mesmas
instruções e devolve o mesmo JSON. Se o filtro do Gemini barrar uma rodada
por conteúdo, a reserva NÃO é chamada; o filtro de palavras do servidor vale
para as duas. Em `/admin`, "Modelo" mostra quem respondeu por último.

⚠️ No plano gratuito, o Google pode usar as mensagens para melhorar os
produtos dele. Avise a turma antes do teste.

## Arquivos que o programa cria

| Arquivo | Para quê |
|---|---|
| `troca/comandos.json` | Fila de ações para o mod executar |
| `troca/estado.json` | Escrito pelo mod: humor, ações, necessidades, relações e eventos do jogo |
| `troca/jogo.json` | Escrito pelo mod: o seu Sim e o lote, para gerar a família |
| `troca/fotos_pedido.json`, `foto.json`, `foto_ok.json` | A conversa das fotos entre o servidor e o mod |
| `dados/fotos/` | Os retratos dos Sims mostrados na página |
| `troca/jogo.json` (`moradores`) | O número de cada morador no jogo, para achar o retrato dele |
| `dados/memoria.json` | Lembranças e opinião de cada Sim (sobrevive a reinícios) |
| `dados/log.jsonl` | Tudo o que a turma mandou e tudo o que a IA decidiu, para o `REGISTRO.md` |
| `dados/cota.json` | Chamadas gastas hoje |

## Contrato com o mod

O mod lê `troca/comandos.json` e executa, em ordem, os comandos com `id`
maior que o último que ele já executou:

```json
{"comandos": [
  {"id": 7, "t": "2026-11-05T11:02:10+00:00", "sim": "Ana", "acao": "discutir", "alvo": "Davi"},
  {"id": 8, "t": "2026-11-05T11:02:10+00:00", "sim": "Davi", "acao": "usar_objeto", "alvo": null,
   "interacao_id": 13192, "interacao_nome": "bed_Sleep", "humor": "triste", "intensidade": 1, "motivo": "lie betrayal"}
]}
```

Ações possíveis (o mod traduz cada uma para uma interação do jogo):
`conversar`, `elogiar`, `discutir`, `fofocar`, `flertar`, `abracar`,
`pedir_desculpas`, `contar_piada`, `ignorar` e `usar_objeto` (qualquer
interação dos objetos do lote, mapeada pelo mod em `troca/opcoes.json`).
Comandos de conversa podem trazer `tom` (amigável, maldoso, travesso...).

## Os Sims

Ninguém é pré-definido: a IA cria a casa, pelo botão **Gerar família nova**
em `/admin` (com uma ideia opcional, ex.: "família que acabou de ganhar na
loteria"). O Sim inicial é o **seu Sim no jogo**, com os traços, a
aspiração e o emprego reais dele, e a história se passa **no lote aberto**
(nome, bairro, o que tem dentro). A IA cria de `MORADORES_MIN` a
`MORADORES_MAX` moradores em volta dele, cada um com:

- nome, gênero e idade (jovem adulto, adulto ou idoso);
- 3 traços e 1 aspiração, escolhidos de listas do jogo-base (`gerador.py`),
  para o mod conseguir aplicá-los depois;
- a relação com o Sim inicial e com os outros, e os laços de cada par
  (primos, melhores amigos, ex-namorados...), que viram as barras de
  amizade e romance dentro do jogo;
- uma história com um segredo ou mágoa que se cruza com a dos outros.

A página mostra as fichas **sem as histórias**: os segredos ficam com os
Sims, e a turma descobre conversando. As histórias completas aparecem no
terminal e em `dados/log.jsonl`.

Gerar substitui a casa inteira e apaga a memória e os relacionamentos dos
moradores antigos. Só quem está no computador do jogo (ou tem a `ADMIN_SENHA`) pode gerar. A casa fica
salva em `sims.json` (o servidor a recarrega ao reiniciar) e em
`troca/casa.json` (para o mod).

No jogo, o mod (`npcgen`) cria os Sims sozinho na casa do Sim ativo, com
nome, gênero, idade, traços e aspiração; a aparência é sorteada pelo jogo.
Com o automático ligado (o padrão), cada geração tira a família anterior e
traz a nova em poucos segundos. O Sim que você controla vira morador como os
outros: a IA decide as ações dele e a turma pode mandar mensagens para ele.
