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
os.environ["GROQ_API_KEY"] = "chave-groq"; os.environ["ANTHROPIC_API_KEY"] = "chave-claude"; os.environ["OPENAI_API_KEY"] = "chave-openai"
import cerebro as C
C.asyncio.sleep = lambda t, _s=asyncio.sleep: _s(0)

deci = {"sim": "Ana", "acao": "conversar", "alvo": "Rui", "interacao_id": 0, "fala": "oi", "diario": "d", "opiniao": "o",
        "humor": "", "intensidade": 0, "motivo_humor": "", "novo_fato": "", "tom": ""}
gemini_chamado = []
async def nao_chame(*a, **k): gemini_chamado.append(1); raise APIError(503, "x")
Modelos.generate_content = lambda s, **k: nao_chame()
c = C.Cerebro("x", "gemini-4-carbon")
assert [r.nome for r in c.principais] == ["Claude", "OpenAI"] and [r.nome for r in c.outras_ias] == ["Groq"]
# 1) Claude responde pela ferramenta
respostas[:] = [(200, {"content": [{"type": "text", "text": "ok"}, {"type": "tool_use", "name": "responder", "input": {"decisoes": [deci]}}]})]
r = asyncio.run(c._chamar("prompt"))
url, corpo, cab = pedidos[-1]
assert url == "https://api.anthropic.com/v1/messages" and cab["x-api-key"] == "chave-claude" and cab["anthropic-version"]
assert corpo["model"] == "claude-haiku-5-5" and corpo["tool_choice"]["name"] == "responder" and "$ref" not in json.dumps(corpo["tools"])
assert r.decisoes[0].sim == "Ana" and c.ultimo_modelo == "Claude/claude-haiku-5-5" and not gemini_chamado
# 2) Claude sobrecarregado (529) -> OpenAI; GPT-5 recusa temperatura -> tenta sem
respostas[:] = [(529, {"error": "overloaded"}),
                (400, {"error": {"message": "Unsupported value: 'temperature' does not support 1.1"}}),
                (200, {"choices": [{"message": {"content": json.dumps({"decisoes": [deci]})}}]})]
r = asyncio.run(c._chamar("prompt"))
assert c.ultimo_modelo == "OpenAI/gpt-5.4-nano" and "temperature" not in pedidos[-1][1] and pedidos[-2][1]["temperature"]
assert pedidos[-1][1]["response_format"]["type"] == "json_schema"
# 3) pagas fora -> Gemini (503) -> Groq
for rr in c.principais: rr._descanso = {m: 1e18 for m in rr.modelos}
respostas[:] = [(200, {"choices": [{"message": {"content": json.dumps({"decisoes": [deci]})}}]})]
C.PRAZO_GEMINI_S = 0.5
r = asyncio.run(c._chamar("prompt"))
assert gemini_chamado and c.ultimo_modelo == "Groq/openai/gpt-oss-120b", c.ultimo_modelo
# 4) IA_ORDEM: Groq primeiro, depois Gemini; OpenAI e Claude de fora; nomes desconhecidos ignorados
os.environ["IA_ORDEM"] = "groq, Gemini, chatgpt, foo"
c2 = C.Cerebro("x", "gemini-4-carbon")
assert c2.ordem == ["groq", "gemini", "openai"], c2.ordem
os.environ["IA_ORDEM"] = '["gemini", "claude"]'
c2 = C.Cerebro("x", "gemini-4-carbon")
assert c2.ordem == ["gemini", "claude"] and c2.principais == [] and [r.nome for r in c2.outras_ias] == ["Claude"]
# Gemini fora -> Claude; na rodada seguinte, Gemini de lado: vai direto ao Claude
gemini_chamado.clear()
respostas[:] = [(200, {"content": [{"type": "tool_use", "name": "responder", "input": {"decisoes": [deci]}}]})] * 2
asyncio.run(c2._chamar("p")); n = len(gemini_chamado)
assert n >= 1 and c2.ultimo_modelo.startswith("Claude")
asyncio.run(c2._chamar("p"))
assert len(gemini_chamado) == n and c2.ultimo_modelo.startswith("Claude")
# 5) sem chave do Gemini, só Claude: funciona
del os.environ["IA_ORDEM"]
c3 = C.Cerebro("", "gemini-4-carbon")
assert c3.client is None and "gemini" not in c3.ordem and c3.ordem[0] == "claude"
print("OK: Claude/GPT como principal, Gemini e Groq de reserva")
