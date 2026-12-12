import asyncio, json, os, sys, tempfile, types
sys.path.insert(0, sys.argv[1])
os.environ.update(TWITCH_CLIENT_ID="cid", TWITCH_CANAL="MinhaLive", TWITCH_POSTAR="confirmacoes")
aiohttp = types.ModuleType("aiohttp")
aiohttp.WSMsgType = types.SimpleNamespace(TEXT="TEXT")
aiohttp.ClientSession = lambda: None
sys.modules["aiohttp"] = aiohttp
import twitch as T
nomes = ["b", "Ana", "Rui", "Lúcia"]
# --- interpretar ---
I = lambda t: T.interpretar(t, "!sims", nomes)
assert I("oi gente") is None and I("!simsx a: b") is None
assert I("!sims") == ("ajuda",)
assert I("!sims Ana: o Davi largou a faculdade") == ("ok", ["Ana"], "o Davi largou a faculdade")
assert I("!SIMS ana, rui: oi") == ("ok", ["Ana", "Rui"], "oi")
assert I("!sims lucia e @Ana: segredo") == ("ok", ["Lúcia", "Ana"], "segredo")
assert I("!sims todos: festa!") == ("ok", "todos", "festa!")
assert I("!sims Ana tem bolo na cozinha") == ("ok", ["Ana"], "tem bolo na cozinha")
assert I("!sims Zé: oi")[0] == "erro" and "Moram aqui" in I("!sims Zé: oi")[1]
assert I("!sims Ana:")[0] == "erro"
# --- Twitch falsa ---
pedidos = []
class R:
    def __init__(s, status, corpo): s.status, s.corpo, s.content_type = status, corpo, "application/json"
    async def __aenter__(s): return s
    async def __aexit__(s, *a): pass
    async def json(s, content_type=None): return s.corpo
codigo_vezes = {"n": 0}
class WS:
    def __init__(s, msgs): s.msgs = list(msgs)
    async def __aenter__(s): return s
    async def __aexit__(s, *a): pass
    async def receive(s, timeout=None):
        if not s.msgs:
            await asyncio.sleep(3600)
        return types.SimpleNamespace(type=aiohttp.WSMsgType.TEXT, data=json.dumps(s.msgs.pop(0)))
def ev(texto, quem="fulano", uid="9", badges=(), mid="m1"):
    return {"metadata": {"message_type": "notification", "subscription_type": "channel.chat.message"},
            "payload": {"event": {"message_id": mid, "chatter_user_name": quem, "chatter_user_id": uid,
                                  "message": {"text": texto}, "badges": [{"set_id": b} for b in badges]}}}
chat = [{"metadata": {"message_type": "session_welcome"}, "payload": {"session": {"id": "S1", "keepalive_timeout_seconds": 10}}},
        ev("!sims Ana: o Rui pegou o carro", mid="a"), ev("!sims Zé: oi", mid="b"), ev("bom dia", mid="c"),
        ev("!sims todos: festa", quem="outro", uid="10", mid="d"), ev("!sims", mid="e"), ev("!sims", mid="f")]
class Sessao:
    closed = False
    def post(s, url, data=None, **k):
        pedidos.append(("POST", url, data))
        if url.endswith("/device"):
            return R(200, {"device_code": "DC", "user_code": "ABCD-1234", "verification_uri": "https://www.twitch.tv/activate?x", "interval": 1, "expires_in": 60})
        if url.endswith("/token"):
            codigo_vezes["n"] += 1
            if codigo_vezes["n"] == 1: return R(400, {"message": "authorization_pending"})
            return R(200, {"access_token": "AT", "refresh_token": "RT", "expires_in": 14000})
    def get(s, url, headers=None, **k):
        pedidos.append(("GET", url, headers))
        ok = headers["Authorization"] == "OAuth AT"
        return R(200 if ok else 401, {"user_id": "77", "login": "casa_bot", "scopes": ["user:read:chat", "user:write:chat"]})
    def request(s, metodo, url, headers=None, json=None, params=None):
        pedidos.append((metodo, url, json or params))
        if url.endswith("/users"): return R(200, {"data": [{"id": "500"}]})
        if url.endswith("/eventsub/subscriptions"): return R(202, {})
        if url.endswith("/chat/messages"): return R(200, {"data": [{"message_id": "bot1", "is_sent": True}]})
    def ws_connect(s, url, heartbeat=None):
        pedidos.append(("WS", url, None)); return WS(chat)
    async def close(s): pass
entregues = []
def entregar(nome, cliente, texto, pedidos_, origem="pagina"):
    entregues.append((nome, cliente, texto, pedidos_, origem))
    if cliente == "twitch:10": return 429, {"erro": "⏳ Espere 12s para mandar de novo."}
    para = nomes if pedidos_ == "todos" else pedidos_
    return 200, {"ok": True, "para": para}
T.asyncio.sleep  # noop
import webbrowser; webbrowser.open = lambda u: None
T.INTERVALO_ENVIO_S = 0
pasta = tempfile.mkdtemp()
tw = T.Twitch(pasta, entregar, lambda: nomes, lambda n: [], sessao=Sessao())
_dormir = asyncio.sleep
async def rapido(t): await _dormir(0 if t < 100 else t)
T.asyncio.sleep = rapido
async def go():
    t = asyncio.create_task(tw.rodar())
    for _ in range(200):
        await _dormir(0.01)
    print(tw.situacao()); t.cancel()
asyncio.run(go())
assert tw.canal == "minhalive" and tw.canal_id == "500" and tw.bot_id == "77"
assert json.load(open(os.path.join(pasta, "twitch_token.json")))["access_token"] == "AT"
sub = next(p for p in pedidos if p[1].endswith("/eventsub/subscriptions"))[2]
assert sub["condition"] == {"broadcaster_user_id": "500", "user_id": "77"} and sub["transport"]["session_id"] == "S1"
assert entregues[0] == ("fulano", "twitch:9", "o Rui pegou o carro", ["Ana"], "twitch") and len(entregues) == 2
falas = [p[2]["message"] for p in pedidos if p[1].endswith("/chat/messages")]
print(falas)
assert falas[0] == "✅ Ana recebeu." and "não achei Zé" in falas[1] and "Espere" in falas[2]
assert sum("Moram na casa" in f for f in falas) == 1          # ajuda não repete em seguida
assert "Lendo".lower() in tw.estado and tw.recebidas == 1
# respostas como "reply" à mensagem original
assert next(p for p in pedidos if p[1].endswith("/chat/messages"))[2]["reply_parent_message_id"] == "a"
# só inscritos
os.environ["TWITCH_QUEM"] = "inscritos"
tw2 = T.Twitch(pasta, entregar, lambda: nomes, lambda n: []); n = len(entregues)
tw2.tratar(ev("!sims Ana: x")["payload"]["event"]); assert len(entregues) == n
tw2.tratar(ev("!sims Ana: x", badges=("subscriber",))["payload"]["event"]); assert len(entregues) == n + 1
# a própria mensagem do bot é ignorada
tw._enviadas.add("zz"); n = len(entregues); tw.tratar(ev("!sims Ana: eco", mid="zz")["payload"]["event"]); assert len(entregues) == n
print("OK: bot da Twitch")
# token salvo: ao religar, não pede código de novo
pedidos.clear(); chat[:] = [{"metadata": {"message_type": "session_welcome"}, "payload": {"session": {"id": "S2"}}}]
os.environ["TWITCH_QUEM"] = "todos"; os.environ["TWITCH_POSTAR"] = "tudo"
feed = [{"n": 1, "tipo": "diario", "sim": "Ana", "texto": "velho"}]
tw3 = T.Twitch(pasta, entregar, lambda: nomes, lambda n: [i for i in feed if i["n"] > n], sessao=Sessao())
T.INTERVALO_TUDO_S = 0
async def go3():
    t = asyncio.create_task(tw3.rodar())
    for _ in range(50): await _dormir(0.01)
    feed.append({"n": 2, "tipo": "diario", "sim": "Rui", "texto": "Hoje briguei com a Ana.", "humor": {"nome": "irritado"}})
    feed.append({"n": 3, "tipo": "jogo", "linhas": [{"icone": "✅", "texto": "Rui discutiu com Ana"}]})
    for _ in range(100): await _dormir(0.01)
    t.cancel()
asyncio.run(go3())
assert not any(p[1].endswith("/device") for p in pedidos)
falas = [p[2]["message"] for p in pedidos if p[1].endswith("/chat/messages")]
print(falas)
assert falas == ["📔 Rui (irritado): Hoje briguei com a Ana.", "✅ Rui discutiu com Ana"]
print("OK: token salvo e TWITCH_POSTAR=tudo")
