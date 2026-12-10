"""Outras IAs além do Gemini.

Pagas: o Claude (ANTHROPIC_API_KEY) e o GPT (OPENAI_API_KEY).
Gratuitas: o Gemini (no cerebro.py), o Groq e qualquer outra no formato da OpenAI.
A ordem em que são tentadas vem de IA_ORDEM no .env (ex.: claude,gemini,groq).

Sobre as gratuitas:

Qualquer serviço com a API no formato da OpenAI (/chat/completions) serve.
Já vem pronto para o Groq (plano gratuito, sem cartão): basta pôr
GROQ_API_KEY no .env. Outro serviço qualquer entra com OUTRA_IA_URL,
OUTRA_IA_CHAVE e OUTRA_IA_MODELOS (ex.: OpenRouter, Cerebras, Mistral).

As reservas recebem as mesmas instruções e devolvem o mesmo JSON que o
Gemini; o servidor confere o JSON do mesmo jeito.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import time

from pydantic import BaseModel, ValidationError

log = logging.getLogger("reservas")

GROQ_URL = "https://api.groq.com/openai/v1"
ANTHROPIC_URL = "https://api.anthropic.com/v1"
OPENAI_URL = "https://api.openai.com/v1"
CLAUDE_MODELOS = "claude-haiku-5-5"
OPENAI_MODELOS = "gpt-5.4-nano,gpt-5.4-mini"
# Preferidos (se existirem na conta); os outros modelos de texto vêm depois.
PREFERIDOS = ["openai/gpt-oss-120b", "moonshotai/kimi-k2-instruct", "qwen/qwen3-32b",
              "meta-llama/llama-4-maverick-17b-128e-instruct", "llama-3.3-70b-versatile",
              "meta-llama/llama-4-scout-17b-16e-instruct", "openai/gpt-oss-20b"]
NAO_E_TEXTO = ("whisper", "tts", "guard", "orpheus", "playai", "distil", "compound", "safeguard", "prompt")
ESPERA_MAX_S = 60
DESCANSO_S = 60  # modelo sem cota/sobrecarregado fica de lado por este tempo
# O plano gratuito do Groq aceita 8000 tokens por minuto (TPM) por modelo, e o
# pedido da rodada passa disso (8.500 em 24/11: erro 413 em todos os modelos).
# Pedidos maiores que este limite (em tokens, contados por baixo) são
# encolhidos tirando itens da lista de objetos da casa. Sobra espaço para a resposta.
LIMITE_TOKENS = int(os.getenv("RESERVA_LIMITE_TOKENS") or 5800)
LETRAS_POR_TOKEN = 3.0  # medido: ~3.2 letras por token nos pedidos em português
SECAO_OBJETOS = "## Coisas que dá para fazer na casa"


def tokens(*textos: str) -> int:
    return int(sum(len(t) for t in textos) / LETRAS_POR_TOKEN)


def encolher(texto: str, sobra_tokens: int) -> str:
    """Tira itens do fim da lista de objetos da casa (que já vem em ordem
    aleatória) até o texto caber em `sobra_tokens`. O resto fica igual."""
    if tokens(texto) <= sobra_tokens or SECAO_OBJETOS not in texto:
        return texto
    antes, _, depois = texto.partition(SECAO_OBJETOS)
    titulo, _, resto = depois.partition("\n")
    linhas = resto.split("\n")
    fim = next((k for k, l in enumerate(linhas) if not l.startswith("- ")), len(linhas))  # fim dos itens
    itens, depois_da_lista = linhas[:fim], linhas[fim:]
    while itens and tokens(antes, titulo, *itens, *depois_da_lista) + len(itens) // 3 > sobra_tokens:
        itens.pop()
    return "\n".join([antes + SECAO_OBJETOS + titulo, *itens, *depois_da_lista])


ESPERA_CURTA_S = 20  # no 429, se o serviço pedir uma espera até isto, espera e tenta de novo


def _espera_do_erro(dados) -> float | None:
    """'Please try again in 12.3s' (ou '1m2.5s') -> segundos."""
    m = re.search(r"try again in (?:(\d+)m)?([\d.]+)(ms|s)", str(dados))
    if not m:
        return None
    s = float(m.group(2)) / (1000 if m.group(3) == "ms" else 1)
    return s + 60 * int(m.group(1) or 0)


def _limite_do_erro(dados) -> int | None:
    """'Limit 8000, Requested 8511' -> 8000 (do erro 413 do Groq)."""
    m = re.search(r"Limit (\d+), Requested (\d+)", str(dados))
    return int(m.group(1)) if m else None


class Reserva:
    def __init__(self, nome: str, url: str, chave: str, modelos: list[str], tipo: str = "openai",
                 encolher: bool = True):
        self.nome, self.url, self.chave, self.modelos = nome, url.rstrip("/"), chave, modelos
        self.tipo = tipo            # "openai" (formato /chat/completions) ou "anthropic" (Claude)
        self.encolher = encolher    # encolher pedidos grandes (Groq: 8000 tokens/min no plano gratuito)
        self._sem_temperatura: set[str] = set()  # modelos que só aceitam a temperatura padrão (GPT-5...)
        self._descanso: dict[str, float] = {}
        self._formato: dict[str, str] = {}  # modelo -> "schema" | "objeto" | "nenhum" (o que ele aceita)
        self._limite: dict[str, int] = {}   # modelo -> tokens que cabem num pedido (aprendido com o 413)
        self.descobrir = not modelos  # sem lista no .env: pergunta ao serviço quais modelos existem


def _lista(nome_env: str, padrao: str) -> list[str]:
    return [m.strip() for m in (os.getenv(nome_env) or padrao).split(",") if m.strip()]


def ias_do_ambiente() -> dict[str, Reserva]:
    """As IAs (fora o Gemini) que têm chave no .env, pelo nome usado em IA_ORDEM."""
    ias = {}
    if os.getenv("ANTHROPIC_API_KEY"):
        ias["claude"] = Reserva("Claude", ANTHROPIC_URL, os.environ["ANTHROPIC_API_KEY"],
                                _lista("CLAUDE_MODELOS", CLAUDE_MODELOS), tipo="anthropic", encolher=False)
    if os.getenv("OPENAI_API_KEY"):
        ias["openai"] = Reserva("OpenAI", OPENAI_URL, os.environ["OPENAI_API_KEY"],
                                _lista("OPENAI_MODELOS", OPENAI_MODELOS), encolher=False)
    for r in reservas_do_ambiente():
        ias["groq" if r.url == GROQ_URL else "outra"] = r
    return ias


NOMES = {"claude": "claude", "anthropic": "claude", "openai": "openai", "gpt": "openai", "chatgpt": "openai",
         "gemini": "gemini", "google": "gemini", "groq": "groq", "outra": "outra"}
ORDEM_PADRAO = ["claude", "openai", "gemini", "groq", "outra"]


def ordem_do_ambiente(tem_gemini: bool) -> list[str]:
    """IA_ORDEM no .env, como lista separada por vírgula (claude,gemini,groq)
    ou array JSON (["claude", "gemini", "groq"]). A primeira é tentada
    primeiro; as seguintes, só se a anterior falhar. IAs sem chave são
    puladas. As que têm chave mas ficaram de fora da lista não são usadas."""
    bruto = (os.getenv("IA_ORDEM") or "").strip()
    if bruto.startswith("["):
        try:
            itens = [str(x) for x in json.loads(bruto)]
        except ValueError:
            log.warning("IA_ORDEM não é um array JSON válido (%s); usando a ordem padrão.", bruto)
            itens = ORDEM_PADRAO
    elif bruto:
        itens = bruto.split(",")
    else:
        itens = ORDEM_PADRAO
    ordem = []
    for item in itens:
        nome = NOMES.get(item.strip().strip("'\"").lower())
        if nome is None:
            log.warning("IA_ORDEM: não conheço \"%s\" (use claude, openai, gemini, groq, outra).", item.strip())
        elif nome not in ordem:
            ordem.append(nome)
    disponiveis = set(ias_do_ambiente()) | ({"gemini"} if tem_gemini else set())
    return [n for n in ordem if n in disponiveis]


def reservas_do_ambiente() -> list[Reserva]:
    lista = []
    if os.getenv("GROQ_API_KEY"):
        modelos = os.getenv("GROQ_MODELOS") or ""
        lista.append(Reserva("Groq", GROQ_URL, os.environ["GROQ_API_KEY"],
                             [m.strip() for m in modelos.split(",") if m.strip()]))
    if os.getenv("OUTRA_IA_URL") and os.getenv("OUTRA_IA_MODELOS"):
        lista.append(Reserva(os.getenv("OUTRA_IA_NOME") or "outra IA", os.environ["OUTRA_IA_URL"],
                             os.getenv("OUTRA_IA_CHAVE") or "",
                             [m.strip() for m in os.environ["OUTRA_IA_MODELOS"].split(",") if m.strip()]))
    return lista


def _tirar_cerca(texto: str) -> str:
    """Alguns modelos embrulham o JSON em ```json ... ``` ou escrevem antes dele."""
    texto = (texto or "").strip()
    m = re.search(r"```(?:json)?\s*(.*?)```", texto, re.S)
    if m:
        texto = m.group(1).strip()
    if not texto.startswith("{"):
        i, j = texto.find("{"), texto.rfind("}")
        if i >= 0 and j > i:
            texto = texto[i:j + 1]
    return texto


def esquema_estrito(esquema: type[BaseModel]) -> dict:
    """JSON Schema sem $ref, com todos os campos obrigatórios e nada a mais
    (o "structured outputs" estrito do Groq/OpenAI exige isso)."""
    bruto = esquema.model_json_schema()
    defs = bruto.pop("$defs", {})

    def resolver(no):
        if isinstance(no, dict):
            if "$ref" in no:
                return resolver(defs[no["$ref"].split("/")[-1]])
            novo = {k: resolver(v) for k, v in no.items() if k not in ("title", "default")}
            if novo.get("type") == "object":
                novo["additionalProperties"] = False
                novo["required"] = list(novo.get("properties", {}))
            return novo
        if isinstance(no, list):
            return [resolver(x) for x in no]
        return no
    return resolver(bruto)


def completar(dados, esquema: type[BaseModel]):
    """Põe valor vazio nos campos que o modelo esqueceu e converte "3" em 3,
    para um detalhe de formato não jogar fora a resposta inteira."""
    import typing
    if not isinstance(dados, dict):
        return dados
    for nome, campo in esquema.model_fields.items():
        tipo = campo.annotation
        origem, args = typing.get_origin(tipo), typing.get_args(tipo)
        valor = dados.get(nome)
        if origem is list:
            item = args[0] if args else None
            valor = valor if isinstance(valor, list) else []
            if isinstance(item, type) and issubclass(item, BaseModel):
                valor = [completar(v, item) for v in valor if isinstance(v, dict)]
            dados[nome] = valor
        elif tipo is int:
            try:
                dados[nome] = int(float(valor)) if valor not in (None, "") else 0
            except (TypeError, ValueError):
                dados[nome] = 0
        elif tipo is str:
            dados[nome] = "" if valor is None else str(valor)
    return dados


def instrucoes_com_formato(instrucoes: str, esquema: type[BaseModel]) -> str:
    return (instrucoes + "\n\nResponda SOMENTE com um objeto JSON válido, sem texto antes ou depois, "
            "seguindo exatamente este JSON Schema (todos os campos são obrigatórios):\n"
            + json.dumps(esquema.model_json_schema(), ensure_ascii=False))


async def _descobrir(r: Reserva, sessao) -> None:
    """Pergunta ao serviço quais modelos a chave pode usar (GET /models)."""
    import aiohttp
    r.descobrir = False
    try:
        async with sessao.get(f"{r.url}/models", headers={"Authorization": f"Bearer {r.chave}"},
                              timeout=aiohttp.ClientTimeout(total=20)) as resp:
            dados = await resp.json(content_type=None)
        nomes = [m["id"] for m in dados.get("data", []) if m.get("active", True)
                 and not any(x in m["id"].lower() for x in NAO_E_TEXTO)]
    except Exception as e:
        log.warning("%s: não consegui listar os modelos (%s); uso a lista padrão.", r.nome, e)
        nomes = []
    ordem = [m for m in PREFERIDOS if m in nomes] + sorted(m for m in nomes if m not in PREFERIDOS)
    r.modelos = ordem or [m for m in PREFERIDOS]
    log.info("%s: modelos de reserva: %s", r.nome, ", ".join(r.modelos[:6]))


async def _chamar_anthropic(r: Reserva, modelo: str, instrucoes: str, texto: str, esquema, temperatura: float,
                            sessao) -> tuple[int, object]:
    """Um pedido à API do Claude (Messages). A resposta vem pela "ferramenta"
    responder, cujo formato é o esquema: assim o JSON sai sempre no formato.
    Devolve (status, resposta validada) ou (status, texto do erro)."""
    import aiohttp
    corpo = {"model": modelo, "max_tokens": 8000, "temperature": min(max(temperatura, 0.0), 1.0),
             "system": instrucoes + "\n\nResponda chamando a ferramenta responder.",
             "messages": [{"role": "user", "content": texto}],
             "tools": [{"name": "responder", "description": "Entrega a resposta no formato pedido.",
                        "input_schema": esquema_estrito(esquema)}],
             "tool_choice": {"type": "tool", "name": "responder"}}
    async with sessao.post(f"{r.url}/messages", json=corpo,
                           headers={"x-api-key": r.chave, "anthropic-version": "2023-06-01"},
                           timeout=aiohttp.ClientTimeout(total=ESPERA_MAX_S)) as resp:
        status = resp.status
        dados = await resp.json(content_type=None) if status == 200 else await resp.text()
    if status != 200:
        return status, dados
    try:
        bloco = next(b for b in dados["content"] if b.get("type") == "tool_use")
        return 200, esquema.model_validate(completar(dict(bloco["input"]), esquema))
    except (StopIteration, KeyError, TypeError, ValidationError, ValueError) as e:
        return -1, f"resposta fora do formato ({str(e).splitlines()[0][:200] if str(e) else type(e).__name__})"


async def perguntar_reservas(reservas: list[Reserva], instrucoes: str, texto: str,
                             esquema: type[BaseModel], temperatura: float, sessao=None):
    """(resposta validada, "serviço/modelo") da primeira reserva que der certo,
    ou None se nenhuma der."""
    import aiohttp
    if not reservas:
        return None
    sistema_com_esquema = instrucoes_com_formato(instrucoes, esquema)
    sistema_simples = instrucoes + "\n\nResponda SOMENTE com um objeto JSON válido, sem texto antes ou depois."
    propria = sessao is None
    sessao = sessao or aiohttp.ClientSession()
    try:
        for r in reservas:
            if r.descobrir:
                await _descobrir(r, sessao)
            modelos = list(r.modelos)[:5]
            de_castigo = [m for m in modelos if r._descanso.get(m, 0) > time.monotonic()]
            if de_castigo and len(de_castigo) == len(modelos):
                volta = min(r._descanso[m] for m in modelos) - time.monotonic()
                log.warning("%s: todos os modelos estão de lado (falharam há pouco); o próximo volta em %s.",
                            r.nome, f"{volta:.0f} s" if volta < 1e8 else "nunca (confira GROQ_MODELOS no .env)")
                continue
            for modelo in modelos:
                if modelo in de_castigo:
                    continue
                if r.tipo == "anthropic":
                    log.info("Perguntando a %s/%s...", r.nome, modelo)
                    try:
                        status, resultado = await _chamar_anthropic(r, modelo, instrucoes, texto, esquema,
                                                                    temperatura, sessao)
                    except (asyncio.TimeoutError, aiohttp.ClientError) as e:
                        log.warning("%s/%s: falha de conexão (%s).", r.nome, modelo, type(e).__name__)
                        r._descanso[modelo] = time.monotonic() + DESCANSO_S
                        continue
                    if status == 200:
                        return resultado, f"{r.nome}/{modelo}"
                    log.warning("%s/%s indisponível (%s: %s).", r.nome, modelo, status, str(resultado)[:200])
                    if status != -1:  # 401/403/404: chave, crédito ou modelo; não adianta tentar logo
                        r._descanso[modelo] = time.monotonic() + (1e9 if status in (401, 403, 404) else DESCANSO_S)
                    continue
                # Até 5 tentativas no mesmo modelo: formato mais simples (400), pedido menor (413)
                # ou uma espera curta pela cota por minuto (429).
                esperou = False
                for _ in range(5):
                    formato = r._formato.get(modelo, "schema")
                    # Com o schema no formato da resposta, não precisa repeti-lo no texto.
                    sistema = sistema_simples if formato == "schema" else sistema_com_esquema
                    limite = r._limite.get(modelo, LIMITE_TOKENS)
                    pedido = (encolher(texto, limite - tokens(sistema) - (300 if formato == "schema" else 0))
                              if r.encolher else texto)
                    if pedido != texto:
                        log.info("%s/%s: pedido encolhido para caber no limite (%d -> %d tokens, contados por baixo).",
                                 r.nome, modelo, tokens(sistema, texto), tokens(sistema, pedido))
                    corpo = {"model": modelo,
                             "messages": [{"role": "system", "content": sistema},
                                          {"role": "user", "content": pedido}]}
                    if modelo not in r._sem_temperatura:
                        corpo["temperature"] = min(max(temperatura, 0.0), 1.5)
                    if "gpt-oss" in modelo:
                        corpo["reasoning_effort"] = "low"  # raciocínio curto: resposta mais rápida, menos tokens
                    if formato == "schema":
                        corpo["response_format"] = {"type": "json_schema", "json_schema": {
                            "name": esquema.__name__.lower(), "strict": True, "schema": esquema_estrito(esquema)}}
                    elif formato == "objeto":
                        corpo["response_format"] = {"type": "json_object"}
                    log.info("Perguntando a %s/%s...", r.nome, modelo)
                    try:
                        async with sessao.post(f"{r.url}/chat/completions", json=corpo,
                                               headers={"Authorization": f"Bearer {r.chave}"},
                                               timeout=aiohttp.ClientTimeout(total=ESPERA_MAX_S)) as resp:
                            status = resp.status
                            dados = await resp.json(content_type=None) if status == 200 else await resp.text()
                    except (asyncio.TimeoutError, aiohttp.ClientError) as e:
                        log.warning("%s/%s: falha de conexão (%s).", r.nome, modelo, type(e).__name__)
                        r._descanso[modelo] = time.monotonic() + DESCANSO_S
                        break
                    if status == 413 and _limite_do_erro(dados) and limite > 1500:
                        # Pedido grande demais para o limite por minuto: encolhe mais e tenta já.
                        r._limite[modelo] = min(limite, _limite_do_erro(dados)) * 3 // 4
                        log.warning("%s/%s: pedido grande demais (%s); encolhendo para %d tokens.",
                                    r.nome, modelo, str(dados)[:160], r._limite[modelo])
                        continue
                    if status == 400 and "temperature" in str(dados).lower() and modelo not in r._sem_temperatura:
                        r._sem_temperatura.add(modelo)  # o modelo só aceita a temperatura padrão: tenta sem
                        continue
                    if status == 400 and formato != "nenhum" and "reasoning_effort" not in str(dados):
                        # não aceitou o formato pedido (ou o JSON saiu inválido): tenta um formato mais simples já
                        r._formato[modelo] = "objeto" if formato == "schema" else "nenhum"
                        log.warning("%s/%s recusou o formato %s (%s); tentando de outro jeito.",
                                    r.nome, modelo, formato, str(dados)[:200])
                        continue
                    espera = _espera_do_erro(dados) if status == 429 else None
                    if espera is not None and espera <= ESPERA_CURTA_S and not esperou:
                        # Cota por minuto: falta pouco para liberar. Esperar sai mais barato que perder a rodada.
                        log.warning("%s/%s: limite por minuto; esperando %.0f s e tentando de novo.",
                                    r.nome, modelo, espera + 1)
                        esperou = True
                        await asyncio.sleep(espera + 1)
                        continue
                    if (status == 404 and r.url == GROQ_URL and not r.descobrir and r.modelos
                            and not getattr(r, "_redescoberto", False)):
                        r._redescoberto = True
                        r.descobrir = True  # na próxima vez, pergunta ao serviço quais modelos existem
                        log.warning("%s/%s não existe mais na sua conta; vou procurar os modelos disponíveis "
                                    "(deixe GROQ_MODELOS vazio no .env para isso ser sempre automático).",
                                    r.nome, modelo)
                    if status != 200:
                        log.warning("%s/%s indisponível (%s: %s).", r.nome, modelo, status, str(dados)[:200])
                        r._descanso[modelo] = time.monotonic() + (1e9 if status in (401, 403, 404) else DESCANSO_S)
                        break
                    conteudo = ""
                    try:
                        conteudo = dados["choices"][0]["message"]["content"] or ""
                        bruto = json.loads(_tirar_cerca(conteudo))
                        return esquema.model_validate(completar(bruto, esquema)), f"{r.nome}/{modelo}"
                    except (KeyError, IndexError, TypeError, ValidationError, ValueError) as e:
                        log.warning("%s/%s devolveu um JSON fora do formato (%s): %s", r.nome, modelo,
                                    str(e).splitlines()[0][:200], conteudo[:200])
                        break
    finally:
        if propria:
            await sessao.close()
    return None
