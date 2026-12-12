# Processo

Como fiz o experimento "A casa que se gera em volta de você", passo a passo. Fiz quase tudo em duas sessões do Claude Code (Anthropic): ideias, código, testes simulados e textos. Eu rodava tudo no meu computador, no jogo de verdade, e devolvia prints e logs para a conversa. Aqui conto o que pedi, o que aceitei, o que recusei e por quê, como conferi cada coisa e onde travei.

Os links das duas sessões estão em `conversas/README.md`.

## 1. Das ideias à escolha (até 15/10)

**O que pedi.** Ideias de experimento para o tema 11 (NPCs generativos e mundos vivos), com uma estimativa de viabilidade de cada uma. Pedi também que uma delas fosse um mod de The Sims 4, que era um projeto pessoal que eu já queria fazer. O ponto de partida foram o meu mapa de futuro, o confronto com o mapa do professor e o texto sobre sociedades simuladas.

**O que saiu.** Seis ideias em duas rodadas. Filtrei contra o enunciado do Movimento 3 e o documento de lições da disciplina, e sobraram três: a casa que se gera no The Sims 4, uma vila 2D em que a turma se muda e a turma como cientista social num dilema de recursos comuns.

**O que aceitei.** A pergunta da ideia 1: quando um mundo vivo se gera em torno do jogador, as pessoas criadas para ele agem como uma família, com história própria, ou como figurantes a serviço do jogador?

**O que recusei.** A ideia de um NPC que só lembra de você. As lições da disciplina já registravam "companheiro de nuvem com memória" como tecnologia madura. O emergente precisava estar em várias IAs formando uma sociedade dentro de um mundo com regras próprias.

**Como conferi.** Pus um prazo de risco: se até 18/10 o mod não obedecesse a comandos vindos de fora do jogo, eu trocaria para a vila 2D (plano B) e manteria a pergunta.

## 2. Primeira versão: mod, bot do Telegram e Gemini (até o teste de 05/11)

**O que pedi.** Um mod que criasse os moradores na casa do meu Sim e executasse ações decididas fora do jogo. Também um bot do Telegram que lesse as mensagens do grupo da turma e as mandasse ao Gemini, no plano gratuito.

**Como ficou.** Três partes que conversam por arquivos JSON numa pasta de troca:
- o mod (`npcgen.py`), que roda dentro do jogo no Python 3.7 dele;
- o bot, que junta as mensagens e chama a IA uma vez por rodada para decidir todos os Sims;
- o gerador, que inventa a família: nomes, traços e aspirações das listas do jogo-base, laços e uma história com um segredo para cada um.

**Correções que eu pedi no caminho:**
- O gerador inventava uma "casa de praia" que não existia. Pedi que ele lesse primeiro o tipo de lote carregado no meu jogo.
- Como o jogo exige pelo menos um Sim na família, pedi que o meu Sim virasse o Sim inicial, com os traços, a aspiração e o emprego reais dele, e que a família fosse gerada em volta dele, com relacionamentos com ele.
- Pedi que, ao gerar uma família nova, os relacionamentos com os moradores antigos também fossem apagados.

**Como conferi.** Com os comandos de diagnóstico do mod no console do jogo (`npcgen.ola`, `npcgen.sims`, `npcgen.testar`, `npcgen.estado`) e com o log que o mod grava na pasta de troca. Muitas interações do jogo têm nomes internos diferentes do que se espera. O catálogo de interações (`npcgen.catalogo`, `npcgen.buscar`) serviu para achar os IDs certos.

**Onde travei.**
- **Empacotar o mod:** o jogo só carrega scripts compilados no Python 3.7. Foi preciso instalar esse Python à parte e empacotar o `.ts4script` (`empacotar.py`).
- **Filtro de conteúdo:** a turma tem todas as idades, então pedi um filtro +18 em três camadas. São elas: a lista de palavras antes da IA, o filtro de segurança do Gemini e a conferência da resposta.

## 3. O teste com a turma (05/11)

O que aconteceu está no `REGISTRO.md`. Em resumo:
- as mensagens longas eram cortadas sem aviso;
- a turma queria falar com vários Sims de uma vez;
- dois Sims morreram de raiva;
- o bot parou de gerar ações sem avisar;
- não dava para saber o que o jogo tinha de fato executado;
- os Sims se desencontravam e ficavam parados.

## 4. Correções depois do teste (08/11)

**O que pedi.** Corrigir os cinco problemas que anotei no teste, escrever o `REGISTRO.md` e trocar a entrada pelo Telegram por uma página com a imagem de cada Sim. Nessa página, a pessoa toca em um, em vários ou em todos para mandar a mensagem.

**O que aceitei:**
- **Emoções:** valem só por uma rodada e somem sozinhas em 4 minutos. As que matam ficam no máximo no nível 2. Um vigia derruba o nível máximo a cada 3 segundos, e a morte fica desligada com o cheat `death.toggle false`.
- **Desencontros:** quem vai ser procurado espera a conversa acontecer antes de ir dormir.
- **Paradas:** a página avisa quando as rodadas param, e diz o motivo.
- **O que aconteceu de verdade:** a página mostra o resultado real de cada ação ("✅ fez", "❌ não conseguiu: motivo").
- **A página da turma** com um link público pelo Cloudflare, sem o Telegram (escolhi "só a página").

**O que recusei.** Na primeira versão da página, eu disse que estava "muito feia". Pedi um redesenho no estilo do The Sims, e esse eu aprovei.

**Uma correção que surgiu no caminho.** Ao adiar ações para evitar desencontros, apareceu um travamento em ciclo: A espera B, B espera C, C espera A. A solução foi adiar só as ações não sociais.

## 5. Os retratos dos Sims (09/11 a 23/11): onde mais travei

Eu queria que a página mostrasse o rosto de cada Sim, e não uma letra.

1. **Foto pela câmera do jogo.** Recusei. A câmera ficava longe, e o print pegava o navegador e o VS Code. Mesmo depois de corrigir, com zoom automático, saía cenário, porta e móveis na frente do Sim. Eu disse que tinha que ser "o documento de imagem do jogo mesmo".
2. **O cache de imagens do jogo** (`localthumbcache.package`). Aceitei, e esse caminho funcionou. A IA decifrou o formato do arquivo, com os retratos e o índice que liga cada imagem ao número do Sim. Para isso, ela usou cópias do arquivo que eu mandei. Conferi pelos retratos da família antiga, que apareceram certos.
3. **O problema:** a família nova ficava sem retrato. Testamos salvar o jogo pelo mod, salvar pelo menu, mostrar uma notificação com o rosto de cada um e rodar `npcgen.retratos`. Nada funcionou. Só reabrir o jogo gravava os retratos. Descobrimos isso rodando o diagnóstico `retratos.py` antes e depois de cada tentativa.
4. **Ler a memória do jogo.** Tentei e não deu: o diagnóstico leu 3 GB e não achou nenhum retrato. A IA explicou que eles ficam como textura na placa de vídeo. Ela também desaconselhou interceptar o DirectX, por risco de derrubar o jogo no dia da apresentação, e eu concordei.
5. **Trocar de lote para forçar a gravação.** Recusei como solução, porque não podia depender de um passo manual. "Tem que ser feito automaticamente."
6. **Recortar o retrato da barra da família, na tela do jogo.** Aceitei. A primeira versão recortava o lugar errado, porque confundia a barra com o retrato grande do canto da tela, e só funcionava em tela cheia. Ajustei por conta própria, fora da conversa, a ordem da barra: ela vai do mais velho para o mais novo. Também acrescentei a detecção de tela escurecida e a conferência de que há um rosto em cada quadradinho.
7. **Recortar da aba de relacionamentos.** Perguntei, e a IA mostrou que os retratos lá têm o mesmo tamanho e seriam mais difíceis de identificar. Ficou de fora.

Como o recorte é pequeno, a página mostra essas imagens num medalhão redondo, em vez de esticar. Quando o jogo é reaberto, o retrato do arquivo, mais nítido, entra sozinho.

## 6. Automação e página de quem conduz (23/11)

**O que pedi e aceitei:**
- O mod liga sozinho ao abrir o jogo, e `npcgen.auto` serve só para desligar.
- O servidor abre a página de administração no navegador.
- A administração não pede senha no computador do jogo. A IA alertou que o link público chega ao servidor como se viesse do próprio computador. Por isso a senha continua valendo para quem vem de fora, e aceitei.
- Um redesenho da administração no mesmo estilo da página da turma.

**O que corrigi.** A família nova não cabia no limite de 8 Sims, porque Sims antigos voltavam ao reabrir saves. Agora, ao gerar, só o meu Sim fica.

## 7. As IAs (23/11 a 25/11)

**Onde travei.** O Gemini gratuito passou a responder quase sempre com sobrecarga (503) ou com modelos que não existiam mais (404). Perguntei se o problema era a minha chave. A IA explicou pelos códigos de erro que era do Google, e não da chave.

**O que pedi e aceitei, em ordem:**
1. **O Groq como reserva gratuita.** A IA tentava modelos demais do Gemini antes de chegar ao Groq. Pedi para limitar, e corrigimos também respostas fora do formato e modelos aposentados.
2. **A estimativa de custo de uma API paga.** Pela conta, dava centavos por aula.
3. **Claude e GPT como opção.**
4. **Uma lista no `.env` (`IA_ORDEM`) com a ordem de prioridade das IAs**, para eu reordenar quando o Gemini estiver fora.

**Como conferi.** Com testes simulados, que fingem cada IA respondendo, falhando ou recusando um parâmetro, e depois no meu computador.

**Uma decisão minha.** Quando mandei a minha pasta do projeto para atualizar, ela tinha mudanças feitas fora desta conversa: a barra, o Groq encolhendo pedidos grandes e esperando a cota. Pedi para juntar as APIs novas sem perder nada disso, e a IA comparou arquivo por arquivo antes de mexer.

## 8. O chat da Twitch (08/12)

**O que pedi.** Mais uma forma de mandar mensagens: pelo chat de uma live na Twitch.

**O que aceitei.** O comando `!sims Nome: mensagem`, que entra pelo mesmo caminho da página, com o mesmo filtro, o mesmo limite e a mesma fila. O login é por código, em twitch.tv/activate. A IA confirmou na documentação da Twitch que o jeito recomendado hoje é o EventSub, e não mais o IRC.

**Como conferi.** Com uma Twitch simulada nos testes. *(Confira e complete: se testou numa live de verdade, diga aqui.)*

## 9. Como eu conferia, em geral

- **No jogo de verdade.** Cada versão do mod e do servidor eu rodava no meu jogo e mandava prints da página, do jogo e dos logs.
- **Diagnósticos.** Quando algo não funcionava, pedia um diagnóstico antes de pedir uma correção: `retratos.py`, `memoria.py`, o `barra.png` com os quadrados achados e os comandos `npcgen.*` no console. Isso evitou correções no escuro.
- **Testes simulados.** A IA escrevia testes que fingem o jogo, a Twitch e as IAs, e só entregava o pacote quando passavam. Eles não substituem o jogo: o zoom da câmera e o print com o jogo atrás de outra janela, por exemplo, só funcionaram ou falharam de verdade no meu computador.
- **Fatos atuais.** Preços das APIs, limites do Groq e as regras da Twitch foram conferidos em páginas oficiais na hora, porque mudam.

## 10. O que eu recusei, em resumo

| Proposta ou saída possível | Por que recusei |
|---|---|
| NPC que só lembra de você | Tecnologia madura, já recusada na disciplina |
| Continuar no Telegram | Não deixava escolher vários Sims nem mostrar os rostos |
| Primeira versão da página | Feia; pedi o redesenho |
| Foto pela câmera do jogo | Cenário na frente do Sim; não é a imagem do jogo |
| Salvar ou trocar de lote para gravar os retratos | Exigiria um passo manual |
| Ler a textura da placa de vídeo | Risco de travar o jogo e semanas de trabalho |
| Recorte da aba de relacionamentos | Mesmo tamanho da barra, mais difícil de identificar |
| Tirar o conflito para os Sims não morrerem | É o que o experimento observa; limitei o nível e desliguei a morte |
| Pagar uma IA como única opção | O experimento precisa rodar de graça; a paga ficou opcional |
