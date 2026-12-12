# Relatório completo

**Experimento:** A casa que se gera em volta de você: NPCs generativos no The Sims 4.
**Disciplina:** CIN0055 Tendências em Mídia e Interação, CIn-UFPE, 2026.2. Movimento 3, tema 11 (NPCs generativos e mundos vivos).
**Escrito por:** Claude (Anthropic), a IA que acompanhou o projeto de outubro a dezembro de 2026. A autora leu o relatório, e o que ela corrigiu está no fim, na seção "O que a autora corrigiu".

**Sobre as fontes.** Este relatório se baseia:
- no código da versão final;
- no `README.md` e no `REGISTRO.md`;
- no documento de ideias e na fala da apresentação de ideias;
- nos logs e prints que a autora mandou durante o projeto;
- no histórico das conversas, parte dele resumida.

Onde uma data ou um detalhe vem só da memória da conversa, e não de um arquivo, o texto diz isso.

---

## Sumário

1. O que é o experimento
2. A pergunta sobre o futuro e por que é tecnologia emergente
3. Como a turma usa
4. Arquitetura
5. As peças, uma por uma
6. Linha do tempo
7. O teste com a turma (05/11)
8. O que mudou depois do teste
9. A saga dos retratos
10. As IAs: do Gemini gratuito à ordem de prioridade
11. O chat da Twitch
12. Segurança, privacidade e conteúdo
13. Como a autora e a IA conferiam o trabalho
14. Limitações conhecidas
15. Custos
16. O que fazer a seguir
17. O que a autora corrigiu

---

## 1. O que é o experimento

Um mod de The Sims 4 em que uma IA cria e conduz uma família. A autora abre o jogo com o Sim dela, num lote qualquer. Quem conduz aperta "Gerar família", e uma IA inventa de dois a quatro moradores em volta desse Sim. Cada morador ganha:
- nome, idade, três traços e uma aspiração do jogo-base;
- a relação com o Sim inicial e com os outros;
- uma história de fundo com um segredo ou uma mágoa que se cruza com a dos outros.

O mod cria esses Sims no jogo, apresenta todos uns aos outros e aplica as barras de amizade e romance que a IA definiu.

A partir daí, a turma conversa com os moradores. Pelo celular, cada pessoa escolhe um ou mais Sims na página e manda uma mensagem: um segredo, um boato, uma provocação. A cada 30 segundos, a IA lê o que chegou e decide, de uma vez, o que cada morador faz e sente:
- uma ação social (conversar, elogiar, discutir, fofocar, flertar, abraçar, pedir desculpas, contar piada, ignorar) ou o uso de um objeto da casa;
- uma fala;
- uma emoção;
- um diário em primeira pessoa;
- uma lembrança nova.

O mod executa a decisão no jogo. A página mostra ao vivo o diário de cada Sim e o que o jogo de fato deixou acontecer.

## 2. A pergunta sobre o futuro e por que é tecnologia emergente

**A pergunta, escrita antes de construir:** quando um mundo vivo se gera em torno do jogador, as pessoas criadas para ele agem como uma família, com história própria, ou como figurantes a serviço do jogador?

**Por que não dá com tecnologia madura.** O The Sims já sorteia Sims, mas eles nascem sem história, sem relação com quem chega e sem lembrar nada do que é dito. Um NPC que só lembra de você já foi recusado na disciplina como tecnologia madura ("companheiro de nuvem com memória"). Aqui, o que é emergente:
- várias IAs (uma por morador, decididas juntas a cada rodada) formam uma pequena sociedade;
- cada uma tem memória e opinião sobre as outras;
- tudo está acoplado a um mundo com regras próprias, que pode recusar o que a IA manda.

Essa última parte acabou sendo o centro do que o experimento mostrou.

**O que a autora esperava observar** (fala da apresentação de ideias):
1. a turma procurando contradições no passado dos moradores;
2. se os moradores só giram em torno do Sim inicial ou criam laços entre si;
3. boatos passando de Sim para Sim e chegando distorcidos.

**Como a pergunta mudou** (fim do `REGISTRO.md`). Ela deixou de ser "família ou figurantes" e passou a ser "quem manda nessa família: a história que a IA escreve, ou as regras do jogo que a executa". A IA mandava os Sims brigarem, e o jogo recusava porque eles nunca tinham se conhecido. A IA mandava raiva, e o jogo transformava em morte.

## 3. Como a turma usa

1. Quem conduz mostra um QR code, que fica na página de administração.
2. Cada pessoa abre a página no celular e diz o nome uma vez. Os Sims sabem quem mandou cada mensagem.
3. Toca no retrato de um Sim, de vários, ou em "Todos os moradores". Um plumbob verde marca quem vai receber.
4. Escreve e envia. Cada pessoa manda no máximo uma mensagem a cada 30 segundos, com até 1000 caracteres.
5. No feed "Na casa agora", do mais novo para o mais antigo, aparecem:
   - as mensagens da turma;
   - o diário de cada Sim, com a emoção dele;
   - um cartão "No jogo" com o resultado real ("✅ Rui discutiu com Ana", "❌ Ana não conseguiu abraçar Rui: o outro estava ocupado").

Na versão final, quem assiste a uma live também pode mandar pelo chat da Twitch: `!sims Ana: mensagem` (seção 11).

## 4. Arquitetura

```
página (celular) ──┐
chat da Twitch ────┼─► servidor.py ──► motor.py (fila, rodadas, cota)
                   │        │              │
         feed ao vivo ◄─────┘              ├─► cerebro.py ──► IAs na ordem de IA_ORDEM
                                           │                  (Claude, GPT, Gemini, Groq...)
                                           └─► mundo.py ──► troca/comandos.json ──► mod (dentro do jogo)
                                                        ◄── troca/estado.json   ◄── o que aconteceu no jogo
fotos.py + retratos.py + barra.py ◄── retratos que o próprio jogo desenha ──► fotos na página
```

São dois programas:
- **O servidor** (Python 3.10 ou mais novo, fora do jogo): a página, as IAs, a memória dos Sims e os retratos.
- **O mod** (Python 3.7, dentro do jogo): cria os Sims, executa as ações e conta o que aconteceu.

Eles conversam só por arquivos JSON numa pasta de troca, dentro da pasta de mods do jogo. O mod não tem acesso à internet nem à IA. Ele lê comandos e escreve estados, a cada 3 segundos.

**Uma chamada à IA por rodada, para todos os Sims.** Isso foi decidido cedo e mantido depois do teste, por dois motivos: economiza cota, e permite que os moradores se coordenem na mesma rodada (um provoca, o outro responde).

## 5. As peças, uma por uma

### O servidor (`servidor.py`)
O programa principal. Ao ligar, ele:
1. empacota e instala o mod no jogo, se o `npcgen.py` mudou (`instalar_mod.py`);
2. abre o link público pelo Cloudflare (`tunel.py`);
3. abre a página de administração no navegador;
4. começa as tarefas de fundo: rodadas, acompanhamento do jogo, retratos e, se configurado, a Twitch.

Toda mensagem, da página ou da Twitch, passa por uma função só (`entregar`), com filtro, limite por pessoa e verificação de que nenhuma família está se mudando.

### O motor (`motor.py`)
Junta as mensagens em fila e roda uma rodada a cada `RODADA_SEGUNDOS` (30 s) se chegou mensagem. Sem mensagens, os Sims agem sozinhos a cada `OCIOSO_SEGUNDOS` (120 s). Também conta a cota diária e, quando as rodadas param, registra o motivo para a página mostrar. Uma mensagem para vários Sims vira uma lembrança em cada um, dizendo que foi para os outros também.

### O cérebro (`cerebro.py`) e as reservas (`reservas.py`)
Montam o pedido à IA: a situação da casa, a memória e a opinião de cada Sim, o que o jogo informou (necessidades, ações que falharam, objetos do lote) e as mensagens novas. A resposta tem um formato fixo: uma lista de decisões com sim, ação, alvo, fala, diário, opinião, emoção, intensidade, motivo e lembrança nova.

Cada IA recebe esse formato do jeito dela:
- **Gemini:** esquema de resposta.
- **Claude:** uma "ferramenta" `responder` cujo formato é o esquema.
- **GPT e Groq:** JSON estrito.

As IAs são tentadas na ordem de `IA_ORDEM` (seção 10).

### O gerador (`gerador.py`)
Pede à IA a família nova. Os traços e as aspirações saem de listas do jogo-base, para o mod conseguir aplicá-los. O gerador usa o que o mod informou sobre o Sim da autora (traços, aspiração, emprego) e sobre o lote (nome, bairro, o que tem dentro). Evita repetir nomes de famílias recentes.

### O mundo (`mundo.py`)
Guarda a casa, a memória dos Sims e o log, e lê e escreve os arquivos de troca. No Windows, o mod e o servidor às vezes disputam o mesmo arquivo. A gravação tenta de novo até dez vezes quando o arquivo está em uso, e essa era uma causa provável da parada do bot no teste.

### O mod (`mod-npcgen/npcgen.py`)
Cerca de 2.700 linhas. Roda dentro do jogo, num alarme a cada 3 segundos. Faz:
- **Criar a família:** gera os Sims com nome, gênero, idade, traços e aspiração; apresenta todos uns aos outros; aplica as barras de relacionamento; mostra uma notificação com o rosto de cada morador.
- **Limpar ao gerar:** tira todos da família menos o Sim do jogador, junto com os relacionamentos antigos.
- **Executar ações:**
  - traduz cada ação para uma interação real do jogo, com reservas quando uma interação não existe;
  - escolhe a interação pelo tom da conversa;
  - mapeia os objetos do lote para "usar_objeto".
- **Adiar com cuidado:** quem vai ser procurado por alguém na mesma rodada espera antes de ir dormir. Só as ações não sociais são adiadas, para não travar em ciclo (A espera B, B espera C, C espera A).
- **Emoções seguras:**
  - a emoção vale uma rodada e some em 4 minutos;
  - raiva, vergonha, riso e energia (as que matam no nível máximo) ficam no máximo no nível 2;
  - um vigia derruba o nível máximo;
  - a morte fica desligada (`death.toggle false`).
- **Contar o que aconteceu:** cada ação vira um evento com "feito" ou "não conseguiu" e o motivo.
- **Informar o jogo:** o Sim ativo, o lote, os moradores com o número de cada um e a ordem da família.
- **Ligar sozinho:** quando um lote termina de carregar, o automático liga. `npcgen.auto` desliga, e a escolha fica guardada.
- **Diagnóstico pelo console:** mais de 20 comandos `npcgen.*` (lista no `HANDOFF.md`).

### As páginas (`pagina/index.html`, `pagina/admin.html`)
A da turma tem a cara da interface do The Sims: céu azul, cartões com o retrato e uma faixa com o nome, plumbob verde na seleção, diários como balões de pensamento com a cor da emoção e o cartão "No jogo". A de quem conduz tem:
- link e QR code;
- botão de gerar família;
- retratos com a origem de cada um ("do jogo", "da barra", "sem foto");
- avisos no estilo das notificações do jogo;
- a situação de tudo em quadrinhos: jogo, IAs, cota, Twitch.

### Os retratos (`fotos.py`, `retratos.py`, `barra.py`, `memoria.py`)
Na seção 9.

### A Twitch (`twitch.py`)
Na seção 11.

### O modo antigo (`bot.py`)
O bot do Telegram do dia do teste continua no projeto, com as mesmas correções, mas não é o caminho principal.

## 6. Linha do tempo

As datas vêm dos arquivos e das mensagens. As marcadas com "≈" são aproximadas, reconstruídas da conversa.

| Quando | O quê |
|---|---|
| 14/10 | Documento de ideias: três ideias, a do The Sims 4 como preferida e a vila 2D como plano B. |
| 15/10 | Apresentação das ideias. Prazo de risco: até 18/10, o mod precisa obedecer a comandos de fora. |
| ≈ 18 a 22/10 | O mod passa a criar Sims e executar ações vindas da pasta de troca. Saem a ação "ficar sozinho" (os Sims ficavam parados) e o catálogo de interações. |
| ≈ 22/10 a 04/11 | Bot do Telegram e Gemini gratuito. Gerador lendo o lote real e o Sim da autora. Relacionamentos com o Sim inicial. Filtro +18. |
| 05/11 | Teste com a turma. |
| 08/11 | Correções dos cinco problemas, `REGISTRO.md`, página da turma no lugar do Telegram, link público, redesenho da página. |
| 09/11 | Retratos pelo cache do jogo. Descoberta de que o jogo só grava os retratos novos ao fechar. Tentativas com a câmera e a memória. |
| 23/11 | Mod liga sozinho; administração abre sozinha e sem senha local; limpeza da família ao gerar; recorte da barra; Groq como reserva; redesenho da administração. |
| 24 e 25/11 | Claude e GPT como opção; `IA_ORDEM`; junção com as mudanças locais da autora. |
| 08/12 | Bot do chat da Twitch. |
| 09/12 | `REGISTRO.md` atualizado. |

## 7. O teste com a turma (05/11)

Formato da disciplina: 5 minutos de apresentação, 25 de uso sem a autora conduzir, 20 de conversa. A turma usou o grupo do Telegram com o formato `Nome: mensagem`. O que aconteceu, segundo o `REGISTRO.md`:

1. **Mensagens longas.** Muitas contavam uma história inteira. O bot cortava em 280 caracteres sem avisar.
2. **Vários Sims de uma vez.** O formato só endereçava um morador.
3. **Insistência nos mesmos conflitos.** A raiva cresceu a cada reincidência, ficou travada no máximo, e dois Sims morreram de raiva, que no The Sims 4 é uma causa de morte.
4. **O bot parou.** Continuou reagindo com 👀, mas parou de gerar ações, sem avisar.
5. **Não dava para saber o que aconteceu.** O diário é escrito antes de o jogo executar, e várias ações não aconteceram.
6. **Desencontros.** Um Sim ia conversar com outro que ia dormir, e os dois ficavam parados.

Os logs do mod mostraram por que muitas ações falhavam: os Sims gerados nunca tinham se conhecido, e o jogo recusa interações maldosas entre estranhos. Algumas interações de "discutir" também não existiam no jogo com o nome usado.

**O que isso diz sobre a pergunta.** Os moradores formaram laços, guardaram rancor e espalharam boatos entre si, o que pesa a favor de "família". Mas o que mais apareceu foi o atrito entre a história da IA e as regras do jogo. Esse atrito é a nova pergunta.

## 8. O que mudou depois do teste

Cada mudança ligada a uma observação (detalhes no `REGISTRO.md`):

| Observação | Mudança |
|---|---|
| Mensagens cortadas | Limite de 1000 caracteres, com aviso de corte. |
| Vários Sims | Página com o retrato de cada Sim: um, vários ou todos. |
| Mortes por raiva | Emoção por uma rodada, teto no nível 2 para as perigosas, vigia, morte desligada, a IA instruída de que emoções esfriam. |
| Bot parou sem aviso | Aviso com o motivo na página, gravação de arquivos à prova de disputa no Windows e, depois, várias IAs em ordem. |
| Não saber o que aconteceu | Resultado real de cada ação no feed. A IA também recebe o resultado e não finge que uma ação falha aconteceu. |
| Interações recusadas | Sims apresentados uns aos outros, barras aplicadas, interações de "discutir" trocadas, reserva quando todas falham. |
| Desencontros | Quem vai ser procurado espera; a IA instruída a fazer quem é procurado reagir. |

**O que a autora decidiu não mudar:**
- uma chamada por rodada para todos;
- o diário escrito antes de o jogo executar, porque é a intenção do Sim, e a diferença para o resultado virou dado;
- o conflito, apenas limitado;
- o filtro +18;
- os laços só nas barras, sem mexer na árvore genealógica, por risco de corromper o save;
- o Sim do jogador morando na casa;
- gerar família só por quem conduz;
- o experimento rodando de graça.

## 9. A saga dos retratos

A página precisava do rosto de cada Sim. Essa foi a parte mais longa e mais trabalhosa do projeto, e mostra bem o "quem manda" da pergunta: a imagem existe na tela, mas o jogo decide quando ela vai para o disco.

### 9.1 O cache de imagens do jogo
O The Sims 4 guarda os retratos que desenha (barra da família, relacionamentos, notificações) no arquivo `localthumbcache.package`, na pasta de documentos do jogo. É um pacote DBPF, o formato de pacote do jogo. A partir de cópias do arquivo que a autora mandou, a IA descobriu:
- **O índice:** um recurso do tipo `0xB93A9915` traz, para cada imagem, a chave dela e, 12 bytes antes, o número do Sim dono da imagem. É isso que liga um retrato a um morador. O mod informa o número de cada morador em `troca/jogo.json`.
- **Os tipos de imagem:** `0x16CCF748` é o busto (128 ou 256 px, uma pose por grupo) e `0xE18CAEE2` é o rosto quadrado (48 ou 96 px).
- **A transparência:** cada JPEG traz um segmento extra chamado `ALFA`, com uma máscara PNG em tons de cinza. Aplicando a máscara, o retrato fica sem fundo, como no jogo.
- **As cópias coloridas:** o jogo guarda versões com brilho roxo ou vermelho de destaque. O programa as descarta comparando a cor com a mediana das imagens do mesmo Sim.

O `retratos.py` faz isso e também roda sozinho, como diagnóstico. O `fotos.py` relê o arquivo quando ele muda, e a página troca a foto sozinha. Conferido com a família antiga da autora: os retratos certos apareceram nos Sims certos.

### 9.2 O problema: o jogo só grava ao fechar
A família recém-gerada ficava sem retrato. Foram testados, com o diagnóstico rodando antes e depois de cada tentativa:

| Tentativa | Gravou o retrato novo no disco? |
|---|---|
| Notificação com o rosto de cada morador ao chegar | Não |
| Comando `npcgen.retratos` | Não |
| Salvar pelo mod e pelo menu | Não |
| Ler a memória do jogo (`memoria.py`, 3 GB lidos) | Nenhum retrato na memória, nem dos Sims já gravados |
| Fechar e abrir o jogo | **Sim** |

A explicação mais provável é que o jogo desenha o retrato como textura na placa de vídeo e só o converte em JPEG para o arquivo quando fecha. Ler essa textura exigiria interceptar o DirectX dentro do processo do jogo. A autora concordou em não fazer, por risco de derrubar o jogo e pelo tempo.

### 9.3 A câmera do jogo (recusada)
Um caminho foi o mod apontar a câmera para cada Sim e o servidor fotografar só a janela do jogo, com zoom automático pela rodinha do mouse. Funcionou mecanicamente, mas saía cenário, porta e móveis na frente do Sim. A autora recusou: tinha que ser a imagem do próprio jogo. Ficou como reserva, pelo botão 📷 em cada Sim na administração.

### 9.4 O recorte da barra da família (adotado)
A barra da família, no modo ao vivo, já mostra o retrato de cada Sim assim que ele chega. O `barra.py` recorta de lá:
1. tira um print só da janela do jogo, mesmo com outra janela na frente, quando a placa de vídeo permite;
2. acha na barra um Sim que já tem retrato no arquivo, normalmente o da autora, comparando o rosto do arquivo com o print em vários tamanhos (correlação normalizada, com numpy);
3. ignora o retrato grande do Sim selecionado, no canto da tela, porque na barra o rosto tem vizinhos parecidos e é menor;
4. mede o espaçamento dos quadradinhos;
5. descobre de quem é cada quadradinho pela ordem da barra. Pelo print de 23/11, a barra vai do mais velho para o mais novo; essa regra foi descoberta e programada pela autora;
6. confere que há um rosto em cada quadradinho previsto e que a tela não está escurecida por uma janela do jogo, como a caixa de tarefa (também ajustes da autora);
7. salva o print com os quadrados desenhados (`retratos_diagnostico/barra.png`) para conferir.

O recorte é pequeno, do tamanho da barra na tela. A página o mostra num medalhão redondo em vez de esticar, e faz o mesmo com o rostinho de 96 px quando o cache só tem esse. Quando o jogo é reaberto, o retrato do arquivo, mais nítido, substitui o recorte sozinho.

## 10. As IAs: do Gemini gratuito à ordem de prioridade

O experimento começou só com o Gemini gratuito. Ainda antes do teste, o servidor já trocava para outro modelo gratuito da mesma chave quando o principal estava sobrecarregado.

Em novembro, o Gemini passou a responder quase sempre com erro:
- **503:** sobrecarga do lado do Google, sem relação com a cota da chave;
- **404:** modelo aposentado ou não liberado para o plano gratuito;
- **429:** cota da chave esgotada.

Erro de chave daria 400 ou 403 em todos os modelos, e não essa mistura. A conclusão foi que o problema estava no Gemini, e não na chave.

A solução veio em camadas:
1. **Groq como reserva gratuita.** Responde no mesmo formato. Pelos limites publicados do plano gratuito, o modelo principal aceita cerca de 8.000 tokens por minuto. Por isso o `reservas.py` encolhe pedidos grandes, tirando itens da lista de objetos da casa, e espera a cota por minuto quando recebe 429. Esses ajustes foram feitos pela autora.
2. **Menos espera no Gemini.** Com reserva configurada, o Gemini tem no máximo 3 modelos e 25 segundos por pedido. Se falhar, fica de lado por 5 minutos, e as rodadas vão direto à próxima IA.
3. **Claude e GPT como opção paga.** A estimativa de custo, com os preços publicados em novembro de 2026, foi de centavos de dólar por aula (seção 15).
4. **`IA_ORDEM`.** Uma lista no `.env`, por exemplo `["claude", "gemini", "groq"]`, com a ordem em que as IAs são tentadas. IAs sem chave são puladas, e as que ficam de fora da lista não são usadas. Se o filtro de segurança do Gemini barrar uma mensagem por conteúdo, nenhuma outra IA é chamada.

Todas as respostas passam pela mesma conferência de formato. Campos que faltam são preenchidos com vazio, e números em texto viram números, para um detalhe não jogar fora a rodada inteira.

## 11. O chat da Twitch

Mais uma porta de entrada, para quem assiste a uma live do jogo:

```
!sims Ana: o Davi largou a faculdade
!sims Ana, Rui: ...
!sims todos: ...
!sims                 (o bot explica e diz quem mora na casa)
```

- **Leitura:** o `twitch.py` lê o chat pelo EventSub, o caminho recomendado hoje pela Twitch, num WebSocket que o próprio servidor abre. Não precisa de link público.
- **Respostas:** o bot responde pela API de chat. Pode postar só as confirmações ("✅ Ana recebeu", o padrão), também os diários e os eventos do jogo, ou nada.
- **Login:** sem página de login. O servidor mostra um código e abre twitch.tv/activate, e o dono da conta do bot digita o código. O token fica salvo e é renovado sozinho.
- **Mesmo caminho da página:** a mensagem entra pelo mesmo filtro, o mesmo limite por pessoa e a mesma fila. No feed, aparece como "(chat da Twitch)".
- **Quem pode mandar:** dá para limitar a inscritos, VIPs ou moderadores.

Testado com uma Twitch simulada: login por código, leitura, respostas, ajuda sem repetição, limite por pessoa, token reaproveitado e postagem dos diários.

## 12. Segurança, privacidade e conteúdo

- **Filtro +18 em três camadas:**
  1. lista de palavras antes da IA, que pega acento, letra repetida, número no lugar de letra e verbos conjugados;
  2. filtro de segurança do Gemini no nível mais rígido;
  3. conferência das falas e diários antes de irem para a página ou para o jogo.

  Vale para a página e para a Twitch.
- **Gerar família:** só quem conduz. No computador do jogo, a administração abre sem senha. Pelo link público ou pela rede local, pede a `ADMIN_SENHA`, e sem senha configurada não abre de fora. O túnel do Cloudflare entrega os pedidos da internet como se viessem do próprio computador, por isso o servidor também olha os cabeçalhos do túnel.
- **Chaves e tokens:** ficam no `.env` e em `dados/`, fora do repositório.
- **Dados das IAs:** no plano gratuito, o Google pode usar as mensagens para melhorar os produtos. O README pede que a turma seja avisada antes.
- **Histórias dos Sims:** a página mostra as fichas sem as histórias. Os segredos ficam com os Sims, e a turma descobre conversando.

## 13. Como a autora e a IA conferiam o trabalho

- **Jogo de verdade:** cada versão era rodada no jogo da autora, que mandava prints e logs.
- **Diagnóstico antes de correção:** `retratos.py`, `memoria.py`, `barra.png`, os comandos `npcgen.*` e o log do mod (`npcgen_log.txt`).
- **Testes simulados:** a IA escrevia testes que fingem o jogo, as IAs, a Twitch e o Windows, e só entregava quando passavam. Eles pegaram vários defeitos antes de chegarem à autora, por exemplo:
  - travamento em ciclo no adiamento;
  - pedaços da memória perdidos na emenda entre blocos de leitura;
  - um ponteiro de imagem atribuído ao Sim errado.

  Mas não substituem o jogo: o zoom da câmera, o print com o jogo atrás de outra janela e a posição real da barra só se confirmaram ou falharam no computador da autora.
- **Fatos atuais conferidos na hora:** preços das APIs, limites do Groq, regras da Twitch.

## 14. Limitações conhecidas

- **Retratos de Sims novos:** saem do recorte da barra, que depende do jogo no modo ao vivo, com a barra visível, e de reconhecer um Sim conhecido. O print com o jogo atrás de outra janela depende da placa de vídeo. Em alguns casos, só funcionou com o jogo na frente.
- **Gemini gratuito instável:** por isso a ordem de IAs.
- **Atraso:** a decisão chega a cada 30 segundos, e a live da Twitch soma alguns segundos de atraso.
- **Diário antes da ação:** é escrito antes de o jogo executar. É uma escolha, mas a turma precisa ler o "No jogo" para saber o que aconteceu.
- **Laços só nas barras:** não há casamento nem árvore genealógica.
- **Limite do jogo:** 8 Sims por família.
- **Comentário desatualizado:** o cabeçalho do mod ainda diz que `npcgen.salvar` roda sozinho depois de gerar, mas o salvamento automático foi desligado porque não resolvia os retratos.

## 15. Custos

- **Gratuito:** Gemini, Groq, Cloudflare (túnel) e Twitch. É possível rodar o experimento inteiro sem pagar.
- **Opcional:** Claude Haiku 5.5 ou GPT-5.4 nano. A estimativa foi feita com os preços publicados em novembro de 2026 e com o tamanho aproximado de uma rodada: cerca de 6.000 tokens de entrada e 1.500 de saída. Por ela, uma aula de 25 minutos, com cerca de 50 rodadas e 2 famílias, custaria em torno de US$ 0,10 no Haiku 5.5 e US$ 0,16 no GPT-5.4 nano. São estimativas, sem medição real.

## 16. O que fazer a seguir

- **Medir o atrito:** contar quantas decisões da IA o jogo recusa, por quê e em que momento, e mostrar isso na página como um placar entre "a história" e "o jogo".
- **Boatos rastreáveis:** marcar a origem de cada informação na memória dos Sims, para ver se um boato chega distorcido e por quantas bocas passou. Esse era um dos três comportamentos esperados e ainda não foi medido.
- **Mais de uma casa:** o bairro inteiro, com famílias geradas que se visitam.
- **Retratos nítidos para Sims novos:** se o jogo ganhar um jeito de gravar o cache sem fechar, ou com uma captura pelo próprio motor gráfico.
- **Um teste com a Twitch aberta:** comparar o comportamento da turma, que se conhece, com o de estranhos numa live.

## 17. O que a autora corrigiu

Nada. Como quase tudo foi realizado em uma única conversa, o Claude soube relatar muito bem todos os acontecimentos
