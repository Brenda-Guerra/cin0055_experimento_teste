# Gemini inteiro fora -> pergunta ao Groq (falso); filtro do Gemini barrou -> não pergunta.
import asyncio, json, os, sys, types
_dormir = asyncio.sleep
sys.path.insert(0, sys.argv[1])
# --- aiohttp falso ---
pedidos = []
respostas = []  # fila de (status, corpo)
class Resp:
    def __init__(s, st, corpo): s.status, s.corpo = st, corpo
    async def __aenter__(s): return s
    async def __aexit__(s, *a): pass
    async def json(s, content_type=None): return s.corpo
    async def text(s): return json.dumps(s.corpo)
modelos_groq = {"data": [{"id": "openai/gpt-oss-120b"}, {"id": "whisper-large-v3"}, {"id": "qwen/qwen3-32b"}, {"id": "openai/gpt-oss-20b"}]}
class Sessao:
    def get(s, url, headers=None, timeout=None):
        pedidos.append((url, None, headers)); return Resp(200, modelos_groq)
    def post(s, url, json=None, headers=None, timeout=None):
        pedidos.append((url, json, headers)); st, corpo = respostas.pop(0); return Resp(st, corpo)
    async def close(s): pass
class ClientError(Exception): pass
sys.modules["aiohttp"] = types.SimpleNamespace(ClientSession=Sessao, ClientError=ClientError, ClientTimeout=lambda total: total)
# --- google.genai falso ---
class APIError(Exception):
    def __init__(s, code, message=""): s.code, s.message = code, message
falhas = {"modo": "429"}
class Modelos:
    async def generate_content(s, model, contents, config):
        if falhas["modo"] == "429": raise APIError(429, "quota")
        if falhas["modo"] == "safety":
            return types.SimpleNamespace(prompt_feedback=types.SimpleNamespace(block_reason="SEXUAL"), candidates=[], parsed=None, text="")
    async def list(s):
        async def gen():
            for n in ["models/gemini-4-carbon", "models/gemini-3.5-transcribe", "models/gemini-nano-banana-2.1"]:
                yield types.SimpleNamespace(name=n, supported_actions=["generateContent"])
        return gen()
cliente = types.SimpleNamespace(aio=types.SimpleNamespace(models=Modelos()))
gt = types.SimpleNamespace(GenerateContentConfig=lambda **k: k, SafetySetting=lambda **k: k,
                           HarmCategory=types.SimpleNamespace(**{n: n for n in ["HARM_CATEGORY_SEXUALLY_EXPLICIT","HARM_CATEGORY_HARASSMENT","HARM_CATEGORY_HATE_SPEECH","HARM_CATEGORY_DANGEROUS_CONTENT"]}),
                           HarmBlockThreshold=types.SimpleNamespace(BLOCK_LOW_AND_ABOVE="L", BLOCK_MEDIUM_AND_ABOVE="M", BLOCK_ONLY_HIGH="H", BLOCK_NONE="N"))
genai = types.SimpleNamespace(Client=lambda api_key: cliente)
google = types.ModuleType("google"); google.genai = genai
sys.modules["google"] = google; sys.modules["google.genai"] = genai
genai.errors = types.SimpleNamespace(APIError=APIError); genai.types = gt
sys.modules["google.genai.errors"] = genai.errors; sys.modules["google.genai.types"] = gt
os.environ["GROQ_API_KEY"] = "chave-falsa"
import cerebro as C
C.asyncio.sleep = lambda t, _s=asyncio.sleep: _s(0)
c = C.Cerebro("x", "gemini-4-carbon")
print("candidatos:", asyncio.run(c._candidatos()))
assert "gemini-3.5-transcribe" not in c.reservas and "gemini-nano-banana-2.1" not in c.reservas
deci = {"sim": "Ana", "acao": "conversar", "alvo": "Rui", "interacao_id": 0, "fala": "oi", "diario": "d", "opiniao": "o",
        "humor": "", "intensidade": 0, "motivo_humor": "", "novo_fato": "", "tom": ""}
# 1º modelo do Groq sem cota, 2º devolve JSON embrulhado em cerca
respostas[:] = [(429, {"error": "rate"}), (200, {"choices": [{"message": {"content": "```json\n" + json.dumps({"decisoes": [deci]}) + "\n```"}}]})]
r = asyncio.run(c._chamar("prompt"))
assert r.decisoes[0].sim == "Ana" and c.ultimo_modelo == "Groq/qwen/qwen3-32b", c.ultimo_modelo
assert pedidos[0][0].endswith("/models") and c.outras_ias[0].modelos == ["openai/gpt-oss-120b", "qwen/qwen3-32b", "openai/gpt-oss-20b"]
assert pedidos[1][0] == "https://api.groq.com/openai/v1/chat/completions" and pedidos[1][2]["Authorization"] == "Bearer chave-falsa"
rf = pedidos[1][1]["response_format"]; esq = rf["json_schema"]["schema"]
assert rf["type"] == "json_schema" and rf["json_schema"]["strict"] and "$ref" not in json.dumps(esq)
assert esq["properties"]["decisoes"]["items"]["additionalProperties"] is False
# formato recusado (400) -> tenta json_object; resposta faltando campos e com número em texto -> completa
c._gemini_de_lado_ate = 0
for rr in c.outras_ias: rr._descanso.clear()
incompleto = {"sim": "Rui", "acao": "conversar", "alvo": "Ana", "intensidade": "2", "fala": "oi", "diario": "d"}
respostas[:] = [(400, {"error": {"message": "response_format json_schema not supported"}}),
                (200, {"choices": [{"message": {"content": json.dumps({"decisoes": [incompleto]})}}]})]
r = asyncio.run(c._chamar("prompt"))
assert r.decisoes[0].intensidade == 2 and r.decisoes[0].tom == "" and pedidos[-1][1]["response_format"]["type"] == "json_object"
# filtro do Gemini barrou: não vai para a reserva
falhas["modo"] = "safety"; c._descanso.clear(); c._gemini_de_lado_ate = 0; n = len(pedidos)
try:
    asyncio.run(c._chamar("prompt")); assert False
except C.ConteudoBloqueado: pass
assert len(pedidos) == n
# Gemini fora e reservas também: erro original do Gemini
falhas["modo"] = "429"; c._descanso.clear(); c._gemini_de_lado_ate = 0
for rr in c.outras_ias: rr._descanso.clear()
respostas[:] = [(503, {}), (503, {}), (503, {})]
try:
    asyncio.run(c._chamar("prompt")); assert False
except C.LimiteAtingido: pass
print("OK: IA de reserva quando o Gemini cai")
# Gemini lento: com reserva, não passa de ~PRAZO e de 3 modelos; depois vai direto ao Groq
import time
C.PRAZO_GEMINI_S = 0.5; C.ESPERA_COM_RESERVA_S = 0.3
chamados = []
async def lento(model, contents, config):
    chamados.append(model); await _dormir(10)
Modelos.generate_content = lambda s, model, contents, config: lento(model, contents, config)
c2 = C.Cerebro("x", "gemini-4-carbon"); c2.reservas = [f"gemini-{i}" for i in range(10)]
respostas[:] = [(200, {"choices": [{"message": {"content": json.dumps({"decisoes": [deci]})}}]})] * 2
t0 = time.monotonic(); r = asyncio.run(c2._chamar("p")); dt = time.monotonic() - t0
print("gemini tentados:", chamados, f"{dt:.1f}s")
assert dt < 2 and len(chamados) <= 3 and c2.ultimo_modelo.startswith("Groq")
n = len(chamados); asyncio.run(c2._chamar("p"))
assert len(chamados) == n  # Gemini de lado: direto à reserva
print("OK: não fica preso no Gemini")
