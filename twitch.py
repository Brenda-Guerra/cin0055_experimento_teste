"""Mensagens para os Sims pelo chat de uma live na Twitch.

No chat:   !sims Ana: o Davi largou a faculdade
           !sims Ana, Rui: ...        (mais de um Sim)
           !sims todos: ...           (a casa inteira)
           !sims                      (o bot responde como usar e quem mora na casa)

Como funciona:
- Lê o chat pelo EventSub da Twitch (WebSocket que o próprio servidor abre:
  não precisa de link público) e responde pela API de chat.
- A mensagem entra pelo mesmo caminho da página (servidor.entregar): mesmo
  filtro +18, mesmo limite por pessoa, mesma fila de rodadas, e aparece no
  feed da página com "(chat da Twitch)".
- Login sem programar página: na primeira vez, o servidor mostra um código
  (no terminal e no /admin) e abre twitch.tv/activate; quem é dono da conta
  do bot digita o código e autoriza. O token fica em dados/twitch_token.json
  e é renovado sozinho.

.env:
  TWITCH_CLIENT_ID   do aplicativo criado em dev.twitch.tv/console (tipo "Público")
  TWITCH_CANAL       o canal da live (o nome que aparece em twitch.tv/<canal>)
  TWITCH_COMANDO     padrão !sims
  TWITCH_POSTAR      nada | confirmacoes (padrão) | tudo (também diários e o que aconteceu no jogo)
  TWITCH_QUEM        todos (padrão) | inscritos | vips | moderadores
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import time
import unicodedata
from pathlib import Path

log = logging.getLogger("twitch")

ESCOPOS = "user:read:chat user:write:chat"
URL_ID = "https://id.twitch.tv/oauth2"
URL_API = "https://api.twitch.tv/helix"
URL_WS = "wss://eventsub.wss.twitch.tv/ws"
MAX_CHAT = 490          # a Twitch aceita até 500 caracteres por mensagem
INTERVALO_ENVIO_S = 1.2  # conta comum: no máximo 1 mensagem por segundo por canal
INTERVALO_AJUDA_S = 20   # a ajuda não é repetida mais que isso, para não poluir o chat
INTERVALO_TUDO_S = 4     # com TWITCH_POSTAR=tudo, no máximo um diário/evento a cada tantos segundos


def _cfg(nome: str, padrao: str = "") -> str:
    return (os.getenv(nome) or padrao).strip()


def configurado() -> bool:
    return bool(_cfg("TWITCH_CLIENT_ID") and _cfg("TWITCH_CANAL"))


def _sem_acento(t: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", t) if unicodedata.category(c) != "Mn").lower().strip()


TODOS = {"todos", "todas", "todo mundo", "casa", "a casa", "geral", "all"}


def interpretar(texto: str, comando: str, nomes: list[str]):
    """Uma linha do chat -> None (não é para o bot), ("ajuda",), ("erro", frase)
    ou ("ok", pedidos, mensagem), com pedidos = "todos" ou [nomes dos Sims]."""
    texto = (texto or "").strip()
    if not texto.lower().startswith(comando.lower()):
        return None
    resto = texto[len(comando):]
    if resto and not resto[0].isspace():
        return None  # "!simsxyz" não é o comando
    resto = resto.strip()
    if not resto:
        return ("ajuda",)
    por_nome = {_sem_acento(n): n for n in nomes}
    if ":" in resto:
        alvo, mensagem = resto.split(":", 1)
    else:  # "!sims Ana o Davi largou a faculdade": a primeira palavra é o Sim
        alvo, _, mensagem = resto.partition(" ")
    alvo, mensagem = alvo.strip().lstrip("@"), mensagem.strip()
    if _sem_acento(alvo) in TODOS:
        pedidos = "todos"
    else:
        partes = [p for p in (x.strip().lstrip("@") for x in
                              alvo.replace(" e ", ",").replace("&", ",").replace("/", ",").split(",")) if p]
        pedidos, desconhecidos = [], []
        for p in partes:
            nome = por_nome.get(_sem_acento(p))
            (pedidos if nome else desconhecidos).append(nome or p)
        if desconhecidos or not pedidos:
            quem = ", ".join(desconhecidos) or alvo
            return ("erro", f"não achei {quem} na casa. Moram aqui: {', '.join(nomes) or 'ninguém ainda'}.")
    if not mensagem:
        return ("erro", f"faltou a mensagem. Use: {comando} Nome: sua mensagem")
    return ("ok", pedidos, mensagem)


def _juntar(nomes: list[str]) -> str:
    return nomes[0] if len(nomes) == 1 else ", ".join(nomes[:-1]) + " e " + nomes[-1]


class Twitch:
    def __init__(self, dados: Path, entregar, nomes_dos_sims, feed_depois, sessao=None):
        self.client_id = _cfg("TWITCH_CLIENT_ID")
        self.canal = _cfg("TWITCH_CANAL").lower().lstrip("#@").split("/")[-1]
        self.comando = _cfg("TWITCH_COMANDO", "!sims")
        self.postar = _cfg("TWITCH_POSTAR", "confirmacoes").lower()
        self.quem = _cfg("TWITCH_QUEM", "todos").lower()
        self.arquivo = Path(dados) / "twitch_token.json"
        self.entregar, self.nomes_dos_sims, self.feed_depois = entregar, nomes_dos_sims, feed_depois
        self.sessao = sessao
        self.token: dict = {}
        self.bot_id = self.bot_login = self.canal_id = None
        self.estado = "ligando"
        self.codigo: dict | None = None  # {"codigo", "url", "ate"} enquanto espera a autorização
        self.recebidas = 0
        self._fila: asyncio.Queue = asyncio.Queue()
        self._enviadas: set[str] = set()  # ids das mensagens que o próprio bot mandou
        self._ajuda_em = 0.0
        self._feed_n = None

    # ---------- situação para o /admin ----------

    def situacao(self) -> dict:
        return {"estado": self.estado, "canal": self.canal, "bot": self.bot_login, "comando": self.comando,
                "postar": self.postar, "recebidas": self.recebidas,
                "codigo": self.codigo["codigo"] if self.codigo else None,
                "url": self.codigo["url"] if self.codigo else None}

    # ---------- token ----------

    def _ler_token(self) -> dict:
        try:
            return json.loads(self.arquivo.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def _salvar_token(self, t: dict) -> None:
        self.token = {"access_token": t["access_token"], "refresh_token": t.get("refresh_token"),
                      "client_id": self.client_id}
        self.arquivo.parent.mkdir(parents=True, exist_ok=True)
        self.arquivo.write_text(json.dumps(self.token), encoding="utf-8")

    async def _validar(self) -> bool:
        async with self.sessao.get(f"{URL_ID}/validate",
                                   headers={"Authorization": f"OAuth {self.token.get('access_token', '')}"}) as r:
            if r.status != 200:
                return False
            d = await r.json()
        faltam = set(ESCOPOS.split()) - set(d.get("scopes") or [])
        if faltam:
            log.warning("Twitch: o token não tem %s; vou pedir a autorização de novo.", ", ".join(faltam))
            return False
        self.bot_id, self.bot_login = d.get("user_id"), d.get("login")
        return True

    async def _renovar(self) -> bool:
        if not self.token.get("refresh_token"):
            return False
        async with self.sessao.post(f"{URL_ID}/token", data={
                "grant_type": "refresh_token", "refresh_token": self.token["refresh_token"],
                "client_id": self.client_id}) as r:
            if r.status != 200:
                log.info("Twitch: não deu para renovar o token (%s); vou pedir a autorização de novo.", r.status)
                return False
            self._salvar_token(await r.json())
        return await self._validar()

    async def _autorizar(self) -> None:
        """Fluxo de código de dispositivo: mostra um código; alguém autoriza em twitch.tv/activate."""
        async with self.sessao.post(f"{URL_ID}/device", data={"client_id": self.client_id, "scopes": ESCOPOS}) as r:
            d = await r.json(content_type=None)
            if r.status != 200:
                raise RuntimeError(f"a Twitch recusou o pedido de código ({r.status}: {d}). "
                                   "Confira o TWITCH_CLIENT_ID e se o aplicativo é do tipo Público.")
        self.codigo = {"codigo": d["user_code"], "url": d["verification_uri"], "ate": time.time() + d["expires_in"]}
        self.estado = "esperando autorização"
        log.warning("Twitch: abra %s e digite o código %s (na conta que vai ser o bot).",
                    d["verification_uri"], d["user_code"])
        try:
            import webbrowser
            await asyncio.to_thread(webbrowser.open, d["verification_uri"])
        except Exception:
            pass
        intervalo = max(1, int(d.get("interval") or 5))
        while time.time() < self.codigo["ate"]:
            await asyncio.sleep(intervalo)
            async with self.sessao.post(f"{URL_ID}/token", data={
                    "client_id": self.client_id, "scopes": ESCOPOS, "device_code": d["device_code"],
                    "grant_type": "urn:ietf:params:oauth:grant-type:device_code"}) as r:
                t = await r.json(content_type=None)
            if r.status == 200:
                self._salvar_token(t)
                self.codigo = None
                if not await self._validar():
                    raise RuntimeError("o token novo não passou na validação")
                log.info("Twitch: autorizado como %s.", self.bot_login)
                return
            if "pending" not in str(t).lower():
                raise RuntimeError(f"autorização recusada ou expirada ({t})")
        self.codigo = None
        raise RuntimeError("o código expirou sem autorização")

    async def _garantir_token(self) -> None:
        self.token = self.token or self._ler_token()
        if self.token.get("client_id") not in (None, self.client_id):
            self.token = {}  # token de outro aplicativo
        if self.token and (await self._validar() or await self._renovar()):
            return
        await self._autorizar()

    # ---------- API ----------

    def _cabecalho(self) -> dict:
        return {"Authorization": f"Bearer {self.token['access_token']}", "Client-Id": self.client_id}

    async def _api(self, metodo: str, caminho: str, **kw):
        """Chama a API; no 401 renova o token e tenta mais uma vez. Devolve (status, json)."""
        for tentativa in range(2):
            async with self.sessao.request(metodo, f"{URL_API}/{caminho}", headers=self._cabecalho(), **kw) as r:
                d = await r.json(content_type=None) if r.content_type == "application/json" else {}
                if r.status != 401 or tentativa:
                    return r.status, d
            if not await self._renovar():
                await self._autorizar()

    async def _achar_canal(self) -> None:
        status, d = await self._api("GET", "users", params={"login": self.canal})
        if status != 200 or not d.get("data"):
            raise RuntimeError(f"não achei o canal '{self.canal}' na Twitch (confira TWITCH_CANAL)")
        self.canal_id = d["data"][0]["id"]

    async def _assinar(self, sessao_ws: str) -> None:
        status, d = await self._api("POST", "eventsub/subscriptions", json={
            "type": "channel.chat.message", "version": "1",
            "condition": {"broadcaster_user_id": self.canal_id, "user_id": self.bot_id},
            "transport": {"method": "websocket", "session_id": sessao_ws}})
        if status not in (200, 202):
            raise RuntimeError(f"a Twitch não deixou ler o chat ({status}: {d})")

    # ---------- mandar no chat ----------

    def dizer(self, texto: str, responder_a: str | None = None) -> None:
        if self.postar != "nada" and texto:
            self._fila.put_nowait((texto[:MAX_CHAT], responder_a))

    async def _enviar(self) -> None:
        while True:
            texto, responder_a = await self._fila.get()
            if not (self.canal_id and self.bot_id):
                continue
            corpo = {"broadcaster_id": self.canal_id, "sender_id": self.bot_id, "message": texto}
            if responder_a:
                corpo["reply_parent_message_id"] = responder_a
            try:
                status, d = await self._api("POST", "chat/messages", json=corpo)
                if status == 200:
                    for m in d.get("data", []):
                        self._enviadas.add(m.get("message_id"))
                        if not m.get("is_sent"):
                            log.info("Twitch: a mensagem do bot não foi publicada (%s).", m.get("drop_reason"))
                else:
                    log.warning("Twitch: não consegui mandar no chat (%s: %s).", status, d)
            except Exception as e:
                log.warning("Twitch: erro ao mandar no chat (%s).", e)
            await asyncio.sleep(INTERVALO_ENVIO_S)

    # ---------- ler o chat ----------

    def _pode(self, evento: dict) -> bool:
        if self.quem == "todos":
            return True
        selos = {b.get("set_id") for b in evento.get("badges") or []}
        aceitos = {"moderadores": {"broadcaster", "moderator"},
                   "vips": {"broadcaster", "moderator", "vip"},
                   "inscritos": {"broadcaster", "moderator", "vip", "subscriber", "founder"}}
        return bool(selos & aceitos.get(self.quem, set()))

    def tratar(self, evento: dict) -> None:
        """Uma mensagem do chat (evento channel.chat.message)."""
        msg_id = evento.get("message_id")
        if msg_id in self._enviadas:
            return  # o próprio bot falando
        texto = (evento.get("message") or {}).get("text") or ""
        pedido = interpretar(texto, self.comando, self.nomes_dos_sims())
        if pedido is None:
            return
        nome = evento.get("chatter_user_name") or evento.get("chatter_user_login") or "alguém"
        if not self._pode(evento):
            return
        if pedido[0] == "ajuda":
            if time.monotonic() - self._ajuda_em >= INTERVALO_AJUDA_S:
                self._ajuda_em = time.monotonic()
                self.dizer(f"Mande para um Sim: {self.comando} Nome: mensagem (ou {self.comando} todos: ...). "
                           f"Moram na casa: {', '.join(self.nomes_dos_sims()) or 'ninguém ainda'}.", msg_id)
            return
        if pedido[0] == "erro":
            self.dizer(f"@{nome} {pedido[1]}", msg_id)
            return
        _, pedidos, mensagem = pedido
        status, corpo = self.entregar(nome, "twitch:" + str(evento.get("chatter_user_id") or nome),
                                      mensagem, pedidos, origem="twitch")
        if status == 200:
            self.recebidas += 1
            para = corpo.get("para") or []
            verbo = "recebeu" if len(para) == 1 else "receberam"
            self.dizer(f"✅ {_juntar(para)} {verbo}" + (" (a mensagem foi cortada)" if corpo.get("cortada") else "")
                       + ".", msg_id)
        else:
            self.dizer(f"@{nome} {corpo.get('erro', 'não deu certo')}", msg_id)

    async def _acompanhar_feed(self) -> None:
        """TWITCH_POSTAR=tudo: diários e o que aconteceu no jogo também vão para o chat."""
        while True:
            await asyncio.sleep(INTERVALO_TUDO_S)
            itens = self.feed_depois(self._feed_n or 0)
            if self._feed_n is None:  # ao ligar, não repete o que já tinha acontecido
                self._feed_n = itens[-1]["n"] if itens else 0
                continue
            for i in itens:
                self._feed_n = i["n"]
                if i.get("tipo") == "diario" and i.get("texto"):
                    humor = (i.get("humor") or {}).get("nome")
                    self.dizer(f"📔 {i['sim']}" + (f" ({humor})" if humor else "") + f": {i['texto']}")
                    break  # um por vez, para não inundar o chat
                if i.get("tipo") == "jogo" and i.get("linhas"):
                    self.dizer(" · ".join(f"{l.get('icone', '')} {l.get('texto', '')}".strip()
                                          for l in i["linhas"][:4]))
                    break

    async def _escutar(self) -> None:
        import aiohttp
        url, assinado = URL_WS, False
        while True:
            async with self.sessao.ws_connect(url, heartbeat=None) as ws:
                limite = 30
                while True:
                    m = await ws.receive(timeout=limite + 10)
                    if m.type != aiohttp.WSMsgType.TEXT:
                        raise ConnectionError(f"conexão do chat fechou ({m.type})")
                    d = json.loads(m.data)
                    tipo = d["metadata"]["message_type"]
                    carga = d.get("payload") or {}
                    if tipo == "session_welcome":
                        limite = carga["session"].get("keepalive_timeout_seconds") or 10
                        if not assinado:  # num "reconnect" a assinatura continua valendo
                            await self._assinar(carga["session"]["id"])
                            assinado = True
                        self.estado = f"lendo o chat de {self.canal} como {self.bot_login}"
                        self._espera = 5
                        log.info("Twitch: %s (comando %s).", self.estado, self.comando)
                    elif tipo == "notification" and d["metadata"].get("subscription_type") == "channel.chat.message":
                        try:
                            self.tratar(carga["event"])
                        except Exception:
                            log.exception("Twitch: erro ao tratar uma mensagem do chat")
                    elif tipo == "session_reconnect":
                        url = carga["session"]["reconnect_url"]
                        break  # conecta no endereço novo antes que a Twitch feche este
                    elif tipo == "revocation":
                        raise RuntimeError(f"a Twitch cancelou a leitura do chat ({carga.get('subscription', {}).get('status')})")

    async def rodar(self) -> None:
        import aiohttp
        self.sessao = self.sessao or aiohttp.ClientSession()
        tarefas = [asyncio.create_task(self._enviar())]
        if self.postar == "tudo":
            tarefas.append(asyncio.create_task(self._acompanhar_feed()))
        self._espera = 5
        try:
            while True:
                try:
                    await self._garantir_token()
                    await self._achar_canal()
                    await self._escutar()
                except asyncio.CancelledError:
                    raise
                except Exception as e:
                    self.estado = f"desconectado: {e}"
                    log.warning("Twitch: %s; tentando de novo em %d s.", e, self._espera)
                    await asyncio.sleep(self._espera)
                    self._espera = min(self._espera * 2, 120)
        finally:
            for t in tarefas:
                t.cancel()

    async def fechar(self) -> None:
        if self.sessao and not self.sessao.closed:
            await self.sessao.close()
