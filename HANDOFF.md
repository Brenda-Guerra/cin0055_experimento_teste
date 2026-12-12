# Handoff: para outra IA continuar este projeto

Leia este arquivo inteiro antes de mexer em qualquer coisa. Ele resume o que o projeto é, como as peças conversam, as regras que não podem ser quebradas e o que está em aberto. Para o histórico e as razões das decisões, leia depois `REGISTRO.md`, `PROCESSO.md` e `RELATORIO-COMPLETO.md`.

## 1. O projeto em cinco linhas

Mod de The Sims 4 com NPCs generativos, feito para a disciplina CIN0055 (CIn-UFPE, 2026.2). Uma IA gera de 2 a 4 moradores em volta do Sim da jogadora, no lote aberto no jogo, e decide a cada rodada o que cada um faz e sente. A turma manda mensagens aos Sims por uma página web (ou pelo chat da Twitch). Um servidor em Python junta as mensagens, chama a IA e passa as decisões ao mod por arquivos JSON. O mod executa no jogo e conta o que de fato aconteceu.

**A pergunta do experimento:** quem manda nessa família, a história que a IA escreve ou as regras do jogo que a executa? Mudanças que apagam esse atrito, como esconder do público as ações recusadas, vão contra o experimento.

## 2. Mapa dos arquivos

| Arquivo | Papel |
|---|---|
| `servidor.py` | **Ponto de entrada** (`python servidor.py`). Servidor aiohttp com as páginas, as APIs, as tarefas de fundo e o `entregar()`, por onde passa toda mensagem, da página ou da Twitch. |
| `motor.py` | Fila de mensagens, rodadas (`RODADA_SEGUNDOS`), rodadas ociosas, cota diária e `problema`, o motivo de parada que a página mostra. |
| `cerebro.py` | Monta o pedido à IA e define o formato da resposta (`Decisao`, `Rodada`). Tenta as IAs na ordem de `IA_ORDEM`. Também guarda o caminho do Gemini (modelos de reserva, filtro de segurança). |
| `reservas.py` | IAs além do Gemini: Claude (Messages API, resposta via ferramenta `responder`), OpenAI, Groq e "outra" (formato `/chat/completions`). Lê `IA_ORDEM`. Encolhe pedidos para o limite de tokens do Groq e completa campos faltantes da resposta. |
| `gerador.py` | Gera a família (modelo `Casa`), usando o Sim ativo e o lote que o mod informou. |
| `mundo.py` | A casa, a memória dos Sims, o log e a leitura e gravação dos JSON de troca (com nova tentativa quando o Windows está com o arquivo em uso). |
| `filtro.py` + `palavras_bloqueadas.txt` | Filtro +18 por palavras (acento, letra repetida, leet, verbos com `~`). |
| `fotos.py` | Retratos na página: lê o cache do jogo, recorta da barra quando falta alguém, e câmera como reserva. Captura de tela no Windows (`mss`, `PrintWindow`). |
| `retratos.py` | Leitor do `localthumbcache.package` (DBPF). Também é CLI de diagnóstico. |
| `barra.py` | Recorte dos retratos da barra da família na tela do jogo (numpy, correlação normalizada). |
| `memoria.py` | Diagnóstico de leitura da memória do jogo. **Desligado** (`RETRATOS_DA_MEMORIA=0`): o teste não achou retratos na memória. |
| `twitch.py` | Bot do chat da Twitch (EventSub por WebSocket, login por device code, `!sims`). |
| `tunel.py` | Link público pelo `cloudflared` (quick tunnel). |
| `instalar_mod.py` | Empacota e instala o mod quando o `npcgen.py` muda. |
| `mod-npcgen/npcgen.py` | **O mod.** Roda dentro do jogo. |
| `mod-npcgen/empacotar.py` | Compila com o Python 3.7 e gera o `.ts4script`. |
| `pagina/index.html` | Página da turma (HTML, CSS e JS num arquivo só, sem build). |
| `pagina/admin.html` | Página de quem conduz. |
| `bot.py` | Modo antigo pelo Telegram (legado, mantido). |
| `testar_sem_telegram.py` | Testa a IA sem a página. |

## 3. Como rodar

1. Instale o Python 3.10 ou mais novo, `pip install -r requirements.txt` e o `cloudflared` (`winget install --id Cloudflare.cloudflared`).
2. Instale também o **Python 3.7**, só para compilar o mod. O jogo só carrega `.pyc` 3.7. Se ele não for achado, ponha o caminho em `PYTHON37`.
3. Copie `.env.exemplo` para `.env` e preencha ao menos uma chave de IA. Veja a seção 6.
4. Rode `python servidor.py`. O mod é instalado em `Documents/Electronic Arts/The Sims 4/Mods/npcgen/`. O jogo só carrega a versão nova do mod quando é **reiniciado**.
5. No jogo, abra o lote com o Sim. O mod liga sozinho, e aparece a notificação "npcgen ligado".
6. A página `http://localhost:8080/admin` abre sozinha. Gere a família por lá.

**Ambiente:** o projeto é feito para Windows. A captura de tela, o `PrintWindow` e a detecção da janela usam `ctypes.windll`. Em Linux, o servidor roda, mas sem retratos recortados nem câmera.

## 4. O contrato entre o servidor e o mod

Pasta de troca: `Mods/npcgen/troca/` (ou `PASTA_TROCA`). O mod roda um alarme a cada 3 segundos (`_tique`, com cada passo isolado em `_passo`).

| Arquivo | Quem escreve | Conteúdo |
|---|---|---|
| `casa.json` | servidor | A família gerada: fichas, laços, `id` da casa |
| `comandos.json` | servidor | `{"comandos": [{id, t, sim, acao, alvo, interacao_id?, interacao_nome?, humor?, intensidade?, motivo?, tom?}]}`. O mod executa os de `id` maior que o último executado. |
| `executado.json` | mod | Último `id` executado |
| `criados.json` | mod | Sims que o mod criou (ids, histórico). **Não apague.** |
| `estado.json` | mod | Humor, ação atual, necessidades, relações e `eventos` (resultado de cada ação: `tipo, sim, acao, alvo, ok, feito, estado`) |
| `jogo.json` | mod | `sim_ativo`, `lote`, `moradores` [{nome, sim_id}] e `barra` (ordem da família) |
| `opcoes.json` | mod | Interações que os objetos do lote oferecem (para `usar_objeto`) |
| `config.json` | mod | `{"auto": true/false}`: a escolha de ligar ou desligar o automático |
| `fotos_pedido.json`, `foto.json`, `foto_ok.json` | ambos | O protocolo da câmera (reserva) |
| `npcgen_log.txt` | mod | Log do mod: **o primeiro lugar a olhar quando algo falha no jogo** |

Ações: `conversar`, `elogiar`, `discutir`, `fofocar`, `flertar`, `abracar`, `pedir_desculpas`, `contar_piada`, `ignorar`, `usar_objeto`. Emoções e intensidades: `EMOCOES` e `INTENSIDADES` em `mundo.py`.

## 5. Regras que não podem ser quebradas

1. **O mod é Python 3.7.** Nada de walrus, `match`, `list[str]` em tempo de execução, nem f-strings com `=`. Confira com `ast.parse(src, feature_version=(3, 7))`.
2. **Não apague `criados.json`.** É como o mod sabe quem ele criou e pode remover.
3. **`npcgen.limpar` só na família de teste.** Ele remove da família todos menos o Sim controlado. Ao gerar, o mod já faz isso de propósito (`SO_O_SEU_SIM_FICA`).
4. **Proteção contra morte.** Mantenha:
   - o teto de intensidade das emoções perigosas (`PERIGOSAS`, no máximo 2);
   - o vigia;
   - `DURACAO_HUMOR_S`;
   - `death.toggle false`.

   Dois Sims morreram de raiva no teste.
5. **Filtro +18 nas três camadas,** inclusive para a Twitch. Se o filtro de segurança do Gemini barrar o conteúdo, **não** repasse a mensagem a outra IA (`ConteudoBloqueado` interrompe a ordem).
6. **Gerar família é só de quem conduz.** A administração não pede senha só no computador do jogo (`e_deste_computador`: loopback e sem cabeçalhos do túnel). O túnel do Cloudflare chega como 127.0.0.1, então não confie só no IP.
7. **O experimento tem que rodar de graça.** IAs pagas são opcionais. A ordem padrão funciona só com Gemini e Groq.
8. **Uma chamada à IA por rodada para todos os Sims.** É decisão de projeto (coordenação e cota), não otimização a desfazer.
9. **Nada de chaves, tokens ou dados pessoais no repositório.** `.env` e `dados/` (inclusive `dados/twitch_token.json`) ficam fora.
10. **Antes de substituir um arquivo, compare com o da autora.** Ela faz mudanças locais, por exemplo no `barra.py` e no `reservas.py`. Junte as suas mudanças às dela, sem sobrescrever.

## 6. Configuração (`.env`)

Lista completa e comentada em `.env.exemplo`. As que mais importam:

| Variável | Para quê |
|---|---|
| `IA_ORDEM` | Ordem das IAs, ex.: `["claude", "gemini", "groq"]`. Nomes: claude, openai, gemini, groq, outra. |
| `GEMINI_API_KEY`, `GROQ_API_KEY` | IAs gratuitas |
| `ANTHROPIC_API_KEY`, `OPENAI_API_KEY` | IAs pagas (opcionais). Modelos em `CLAUDE_MODELOS`, `OPENAI_MODELOS`. |
| `RODADA_SEGUNDOS`, `OCIOSO_SEGUNDOS`, `LIMITE_DIARIO` | Ritmo e freio de cota |
| `INTERVALO_POR_PESSOA`, `MAX_CARACTERES` | Limites por mensagem |
| `MORADORES_MIN`, `MORADORES_MAX` | Tamanho da família |
| `ADMIN_SENHA` | Só para abrir `/admin` de outro aparelho |
| `TUNEL`, `CLOUDFLARED` | Link público |
| `RETRATOS_DA_BARRA`, `FOTOS_CAMERA`, `FOTO_*` | Retratos |
| `TWITCH_CLIENT_ID`, `TWITCH_CANAL`, `TWITCH_COMANDO`, `TWITCH_POSTAR`, `TWITCH_QUEM` | Chat da Twitch |
| `SIMS_MODS`, `PYTHON37`, `PASTA_TROCA`, `EMPACOTAR_MOD` | Onde instalar e como compilar o mod |

## 7. Comandos do mod (console do jogo, Ctrl+Shift+C)

`npcgen.ola` (vivo? onde está a troca?), `npcgen.auto` (liga ou desliga; liga sozinho ao carregar o lote), `npcgen.criar`, `npcgen.limpar`, `npcgen.executar`, `npcgen.sims`, `npcgen.estado`, `npcgen.jogo`, `npcgen.lacos`, `npcgen.retratos`, `npcgen.salvar`, `npcgen.testar <ação> <Sim> <Alvo>`, `npcgen.humor <emoção> <Sim> [1|2|3]`, `npcgen.humores`, `npcgen.tons`, `npcgen.acoes`, `npcgen.buscar <texto>`, `npcgen.listar <tipo>`, `npcgen.catalogo`, `npcgen.mapear`, `npcgen.tracos`, `npcgen.trilhas`, `npcgen.veraspiracao`. A descrição de cada um está no cabeçalho do `npcgen.py`.

## 8. Diagnósticos

- `python retratos.py`: o que o cache do jogo tem de cada morador. Grava em `retratos_diagnostico/`.
- `retratos_diagnostico/barra.png`: o último print usado no recorte da barra, com os quadrados e os nomes.
- `python memoria.py`: leitura da memória do jogo (deu zero retratos; fica como registro).
- `python testar_sem_telegram.py`: uma rodada da IA sem página nem jogo.
- `/admin`, seção "Por dentro": jogo, IAs (ordem e quem respondeu), cota, mod, lote, Twitch.
- `troca/npcgen_log.txt` e o terminal do servidor.

## 9. Testes

A pasta `testes/` tem testes que **fingem** o jogo, as IAs e a Twitch. Eles não precisam de chave nem do jogo. Rode da raiz do projeto, passando o caminho do projeto:

```
python testes/teste_twitch.py .
python testes/teste_claude.py .
python testes/teste_reservas.py .
python testes/teste_auto_carregar.py mod-npcgen/npcgen.py
python testes/teste_abrir_admin.py .
```

Eles cobrem a lógica, mas não substituem o jogo. Captura de tela, zoom, posição real da barra e criação de Sims só se confirmam no Windows com o jogo aberto. Peça prints e o `npcgen_log.txt` à autora antes de concluir que algo funciona.

## 10. O que está em aberto

1. **Recorte da barra.** Funciona, mas depende de o jogo estar no modo ao vivo com a barra visível, e da placa de vídeo permitir o `PrintWindow` com a janela coberta. Se falhar, comece pelo `barra.png`.
2. **Retrato de Sims novos em boa resolução.** O jogo só grava no cache ao fechar. Salvar, notificações e leitura de memória já foram testados e não funcionam. Não repita esses caminhos.
3. **Gemini gratuito instável** (503 e 404 frequentes). A ordem de IAs contorna.
4. ~~**Comentário desatualizado no cabeçalho do mod**~~ — resolvido em 12/12: o cabeçalho agora diz que `npcgen.salvar` não roda mais sozinho (`SALVAR_PARA_RETRATOS = False`).
5. **Twitch:** testada só com simulação. Falta um teste numa live de verdade.
6. **Ideias para continuar** (seção 16 do relatório): medir o atrito entre a IA e o jogo, rastrear a origem dos boatos, várias casas no bairro.

## 11. Como trabalhar com a autora

- Ela escreve em português do Brasil.
- Ela quer tudo **automático**. Uma solução que dependa de um passo manual dela no jogo, como salvar, reabrir ou digitar comando, costuma ser recusada.
- Ela julga pelo resultado visual: a página e os retratos precisam ficar bonitos, não só funcionar.
- Entregue o projeto inteiro como zip e diga quais arquivos mudaram. Ela pode ter mudado outros localmente.
- Quando não for possível ver o problema, peça o diagnóstico (print, `barra.png`, log) em vez de tentar uma terceira correção às cegas.

## 12. Como este handoff foi testado

Testei em 12/12/2026, numa conversa nova do Claude Code, sem nada das conversas anteriores. Dei só o repositório do GitHub e este handoff, e pedi que a IA lesse os dois, conferisse o código e dissesse se conseguiria continuar o projeto.

**O que a IA conseguiu sozinha:**
- Achou no repositório todos os arquivos da tabela da seção 2.
- Encontrou no código todas as travas da seção 5 (`PERIGOSAS`, o vigia, `DURACAO_HUMOR_S`, `death.toggle`, `ConteudoBloqueado`, `e_deste_computador`, `SO_O_SEU_SIM_FICA`).
- Confirmou que o `npcgen.py` passa na checagem de Python 3.7 e que todos os `.py` compilam.
- Achou o problema em aberto do item 4 da seção 10 (o comentário do cabeçalho do mod contradizia o código).
- Disse que o handoff sozinho bastou para se situar.

**O que faltou, e não era culpa do texto:** eu tinha subido para o GitHub uma versão antiga da pasta. Faltavam `testes/`, `.gitignore`, `PROCESSO.md`, `RELATORIO-COMPLETO.md` e o próprio `HANDOFF.md`, e o `.env.exemplo` ainda era o da época do Telegram. Também havia `__pycache__/` versionado. Sem a pasta de testes, a IA não conseguiu rodar os testes da seção 9.

**O que corrigi depois do teste:**
- Subi a versão completa do repositório.
- Corrigi o comentário do `npcgen.salvar` no cabeçalho do mod.
- Acrescentei `ARQUIVO_PALAVRAS` ao `.env.exemplo`.
- Tirei o `__pycache__/` do Git.

A conversa do teste está em `conversas/README.md`.
