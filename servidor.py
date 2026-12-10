"""Servidor da página da turma (substitui o bot do Telegram).

    python servidor.py

- Página da turma:      /        (fotos dos Sims, mensagem para um, vários ou todos, e o feed ao vivo)
- Quem conduz:          /admin   (senha ADMIN_SENHA do .env: gerar casa, link público com QR, situação)

Ao iniciar: empacota o mod se mudou, abre o link público (cloudflared) e
começa as rodadas. O feed mostra as mensagens, os diários e o que de fato
aconteceu no jogo.
"""
import asyncio
import logging
import os
import re
import time
from collections import deque
from pathlib import Path

from aiohttp import web
from dotenv import load_dotenv

from cerebro import Cerebro, ErroCerebro, LimiteAtingido
from filtro import bloqueado
from fotos import Fotos, JogoEscondido
from gerador import Gerador, descrever_lote
from instalar_mod import preparar_mod
from motor import Motor
from mundo import EMOCOES, INTENSIDADES, Mundo, descrever
from tunel import Tunel, ip_local

load_dotenv()
logging.basicConfig(format="%(asctime)s %(name)s %(levelname)s %(message)s", level=logging.INFO)
logging.getLogger("aiohttp.access").setLevel(logging.WARNING)
log = logging.getLogger("servidor")

AQUI = Path(__file__).resolve().parent
PORTA = int(os.getenv("PORTA") or 8080)
ADMIN_SENHA = os.getenv("ADMIN_SENHA") or ""
RODADA_S = float(os.getenv("RODADA_SEGUNDOS") or 30)
INTERVALO_PESSOA_S = float(os.getenv("INTERVALO_POR_PESSOA") or 30)
MAX_CARACTERES = int(os.getenv("MAX_CARACTERES") or 1000)
MAX_NOME = 30
# O jogo só grava no disco o retrato de um Sim novo quando é fechado. Até lá,
# a câmera tira sozinha uma foto provisória de quem ainda não tem retrato do
# jogo (FOTOS_PROVISORIAS=0 desliga). FOTOS_CAMERA=1 fotografa todos depois de gerar.
FOTOS_PROVISORIAS = (os.getenv("FOTOS_PROVISORIAS") or "0") == "1"
FOTOS_CAMERA = (os.getenv("FOTOS_CAMERA") or "0") == "1"
ESPERA_RETRATO_S = 12  # antes de usar a câmera, dá esse tempo para o retrato do jogo aparecer
SESSAO_MAX_S = 300     # sessão de fotos sem resposta do mod por mais que isso é dada como perdida

SITUACAO_MOD, _troca_do_mod = preparar_mod()
mundo = Mundo(os.getenv("ARQUIVO_SIMS", "sims.json"),
              os.getenv("PASTA_TROCA") or _troca_do_mod or "troca",
              os.getenv("PASTA_DADOS", "dados"))
_reservas = [m.strip() for m in os.getenv("GEMINI_RESERVAS", "").split(",") if m.strip()] or None
cerebro = Cerebro(os.getenv("GEMINI_API_KEY") or "", os.getenv("GEMINI_MODELO", "gemini-3.5-flash-lite"),
                  reservas=_reservas)
gerador = Gerador(cerebro, int(os.getenv("MORADORES_MIN") or 2), int(os.getenv("MORADORES_MAX") or 4),
                  arquivo_recentes=mundo.dados / "nomes_recentes.json", ler_jogo=mundo.jogo_info)
motor = Motor(mundo, cerebro, ocioso_s=float(os.getenv("OCIOSO_SEGUNDOS") or 120),
              limite_diario=int(os.getenv("LIMITE_DIARIO") or 400))
fotos = Fotos(mundo.troca, mundo.dados / "fotos")
tunel = Tunel(PORTA)
twitch = None  # criado em ao_iniciar se TWITCH_CLIENT_ID e TWITCH_CANAL estiverem no .env


# ---------- o feed ao vivo da página ----------

class Feed:
    """Últimos acontecimentos, numerados; a página pede 'o que veio depois de n'."""

    def __init__(self, tamanho: int = 300):
        self.itens = deque(maxlen=tamanho)
        self.n = 0

    def por(self, tipo: str, **dados) -> dict:
        self.n += 1
        item = {"n": self.n, "t": int(time.time()), "tipo": tipo, **dados}
        self.itens.append(item)
        return item

    def depois(self, n: int, limite: int = 60) -> list[dict]:
        return [i for i in self.itens if i["n"] > n][-limite:]


feed = Feed()


# ---------- textos ----------

VERBOS = {"conversar": "conversou com", "elogiar": "elogiou", "discutir": "discutiu com",
          "fofocar": "fofocou com", "flertar": "flertou com", "abracar": "abraçou",
          "pedir_desculpas": "pediu desculpas a", "contar_piada": "contou piada para"}
INFINITIVOS = {"conversar": "conversar com", "elogiar": "elogiar", "discutir": "discutir com",
               "fofocar": "fofocar com", "flertar": "flertar com", "abracar": "abraçar",
               "pedir_desculpas": "pedir desculpas a", "contar_piada": "contar piada para",
               "usar_objeto": "fazer"}
MOTIVOS = [("has_met", "eles ainda não se conheciam"), ("ainda não começou", "o outro estava ocupado"),
           ("fora do lote", "alguém não estava no lote"), ("skill level", "falta habilidade"),
           ("não existe", "essa interação não existe no jogo"), ("nenhum objeto", "nada na casa permite isso"),
           ("sem id", "interação desconhecida")]


def interacao_legivel(nome: str) -> str:
    """'mixer_social_YellAT_targeted_mean' -> 'yell at'"""
    nome = re.sub(r"^mixer_socials?_", "", str(nome or ""))
    nome = re.split(r"_(?:targeted|group)", nome, flags=re.I)[0]
    return re.sub(r"([a-z])([A-Z])", r"\1 \2", nome).replace("_", " ").lower().strip()


def evento_do_jogo(e: dict) -> dict | None:
    """Um evento do mod vira uma linha do 'No jogo' (ou None, se não interessa à turma)."""
    tipo = e.get("tipo")
    if tipo == "acalmou":
        return {"icone": "🛟", "texto": f"O mod acalmou {e['sim']} (emoção no nível máximo pode matar)"}
    if tipo != "acao" or e.get("estado") == "nada":
        return None
    acao = e.get("acao", "")
    alvo = interacao_legivel(e.get("alvo")) if acao == "usar_objeto" else (e.get("alvo") or "")
    if e.get("ok"):
        feito = interacao_legivel(e.get("feito"))
        if acao == "usar_objeto":
            return {"icone": "✅", "texto": f"{e['sim']} foi fazer: {feito}"}
        return {"icone": "✅", "texto": f"{e['sim']} {VERBOS.get(acao, acao)} {e.get('alvo', '')} ({feito})"}
    motivo = next((pt for chave, pt in MOTIVOS if chave in (e.get("feito") or "").lower()), "o jogo recusou")
    return {"icone": "❌", "texto": f"{e['sim']} não conseguiu {INFINITIVOS.get(acao, acao)} {alvo}: {motivo}"}


def diario(d) -> dict:
    humor = None
    if d.humor in EMOCOES:
        emoji, nome = EMOCOES[d.humor]
        humor = {"emoji": emoji * max(d.intensidade, 1), "nome": nome,
                 "forca": INTENSIDADES.get(d.intensidade, "")}
    if humor:
        humor["chave"] = d.humor  # a página pinta cada emoção de uma cor
    return {"sim": d.sim, "acao": descrever(d), "humor": humor, "texto": d.diario,
            "fala": d.fala, "alvo": d.alvo, "foto": fotos.url(d.sim)}


def ficha(s: dict) -> dict:
    return {"nome": s["nome"], "genero": s.get("genero"), "idade": s.get("idade"),
            "tracos": s.get("tracos", []), "aspiracao": s.get("aspiracao"), "emprego": s.get("emprego"),
            "relacao": s.get("relacao"), "existente": bool(s.get("existente")),
            "lacos": s.get("lacos", []), "foto": fotos.url(s["nome"]),
            # recorte pequeno da barra: a página mostra num círculo, sem esticar
            "foto_recorte": situacao_do_retrato(s["nome"]).startswith("recortado da barra") or fotos.pequena(s["nome"])}


# ---------- a página da turma ----------

async def pagina(request):
    return web.FileResponse(AQUI / "pagina" / "index.html")


async def pagina_admin(request):
    return web.FileResponse(AQUI / "pagina" / "admin.html")


def sims_na_pagina() -> list[dict]:
    """Os Sims da casa que estão mesmo no jogo. Se o mod não conseguiu criar
    algum (ex.: limite de 8 por família), ele não aparece para a turma.
    Enquanto a família nova ainda está chegando, mostra todos."""
    jogo = mundo.jogo_info() or {}
    no_jogo = {m.get("nome") for m in jogo.get("moradores", [])} | {(jogo.get("sim_ativo") or {}).get("nome")}
    gerados = [s for s in mundo.sims if not s.get("existente")]
    if not any(s["nome"] in no_jogo for s in gerados):
        return list(mundo.sims)
    return [s for s in mundo.sims if s.get("existente") or s["nome"] in no_jogo]


async def api_casa(request):
    lote = (mundo.jogo_info() or {}).get("lote") or {}
    return web.json_response({
        "sims": [ficha(s) for s in sims_na_pagina()], "lote": lote.get("nome") or "",
        "gerando": motor.gerando, "problema": motor.problema, "max_caracteres": MAX_CARACTERES,
    })


async def api_feed(request):
    try:
        n = int(request.query.get("depois", "0"))
    except ValueError:
        n = 0
    return web.json_response({"itens": feed.depois(n), "ultimo": feed.n})


ultimo_envio: dict[str, float] = {}


async def api_mensagem(request):
    try:
        dados = await request.json()
    except Exception:
        return web.json_response({"erro": "pedido inválido"}, status=400)
    status, corpo = entregar(dados.get("nome"), str(dados.get("cliente") or request.remote or ""),
                             dados.get("texto"), dados.get("sims"))
    return web.json_response(corpo, status=status)


def entregar(nome, cliente: str, texto, pedidos, origem: str = "pagina") -> tuple[int, dict]:
    """Uma mensagem para um ou mais Sims, venha da página ou do chat da Twitch:
    mesmo filtro, mesmo limite por pessoa, mesma fila. Devolve (status HTTP, corpo)."""
    nome = " ".join(str(nome or "").split())[:MAX_NOME]
    cliente = str(cliente or "")[:64]
    inteiro = str(texto or "").strip()
    if not nome:
        return 400, {"erro": "Diga seu nome antes de mandar."}
    if bloqueado(nome):
        return 400, {"erro": "🙈 Esse nome foi barrado pelo filtro."}
    if motor.gerando:
        return 409, {"erro": "🏗️ Uma família nova está se mudando agora. Espere ela aparecer."}
    if pedidos == "todos":
        sims = [s["nome"] for s in sims_na_pagina()]
    else:
        sims = [s["nome"] for s in (mundo.achar_sim(n) for n in (pedidos or [])) if s]
        sims = list(dict.fromkeys(sims))
    if not sims:
        return 400, {"erro": "Escolha pelo menos um Sim."}
    if not inteiro:
        return 400, {"erro": "Escreva a mensagem."}
    texto = inteiro[:MAX_CARACTERES]
    if bloqueado(texto):
        mundo.registrar("bloqueada", de=nome, sims=sims, origem=origem)
        return 400, {"erro": "🙈 Mensagem barrada pelo filtro (conteúdo impróprio)."}
    agora = time.monotonic()
    espera = INTERVALO_PESSOA_S - (agora - ultimo_envio.get(cliente, -1e9))
    if espera > 0:
        return 429, {"erro": f"⏳ Espere {int(espera) + 1}s para mandar de novo.", "espera": int(espera) + 1}
    ultimo_envio[cliente] = agora
    for sim in sims:
        motor.receber(nome, sim, texto, outros=sims)
    feed.por("mensagem", de=nome, para=sims, texto=texto, origem=origem)
    log.info("Mensagem de %s para %s (%d caracteres, %s).", nome, ", ".join(sims), len(texto), origem)
    return 200, {"ok": True, "para": sims, "cortada": len(inteiro) > MAX_CARACTERES}


# ---------- quem conduz ----------

# Cabeçalhos que o túnel (cloudflared) ou outro proxy põem. O túnel entrega
# os pedidos da internet a partir deste mesmo computador, então "veio de
# 127.0.0.1" sozinho NÃO quer dizer que é quem está na frente do computador.
CABECALHOS_DE_FORA = ("Cf-Connecting-Ip", "Cf-Ray", "Cf-Visitor", "X-Forwarded-For", "X-Forwarded-Host",
                      "X-Real-Ip", "Forwarded")


def e_deste_computador(request) -> bool:
    """O pedido veio do navegador deste computador (http://localhost:PORTA)?"""
    if request.remote not in ("127.0.0.1", "::1"):
        return False
    if any(c in request.headers for c in CABECALHOS_DE_FORA):
        return False
    host = (request.host or "").rsplit(":", 1)[0].strip("[]").lower()
    return host in ("localhost", "127.0.0.1", "::1")


def autorizado(request) -> bool:
    """Neste computador, sem senha. De fora (túnel, Wi-Fi), só com ADMIN_SENHA."""
    if e_deste_computador(request):
        return True
    return bool(ADMIN_SENHA) and request.headers.get("X-Senha") == ADMIN_SENHA


def proibido():
    msg = ("Senha errada." if ADMIN_SENHA else
           f"Abra http://localhost:{PORTA}/admin no computador do jogo (de fora, só com ADMIN_SENHA no .env).")
    return web.json_response({"erro": msg}, status=403)


async def api_status(request):
    if not autorizado(request):
        return proibido()
    jogo = mundo.jogo_info() or {}
    ativo = jogo.get("sim_ativo") or {}
    estado = "gerando casa" if motor.gerando else ("pensando uma rodada" if motor._lock.locked() else "esperando")
    return web.json_response({
        "link": tunel.link, "link_erro": tunel.erro, "link_local": f"http://{ip_local()}:{PORTA}",
        "estado": estado, "problema": motor.problema, "mod": SITUACAO_MOD, "troca": str(mundo.troca),
        "rodada": mundo.rodada, "fila": len(motor.pendentes), "cota": motor.chamadas_restantes(),
        "modelo": cerebro.ultimo_modelo or "", "ordem_ias": [cerebro.nome_da_ia(n) for n in cerebro.ordem], "moradores": [s["nome"] for s in sims_na_pagina()],
        "fotos": {"disponivel": fotos.disponivel, "motivo": fotos.motivo, "faltam": fotos.sessao,
                  "aviso": fotos.aviso, "lista": fotos.fotos_atuais([s["nome"] for s in sims_na_pagina()]),
                  "cache": str(fotos.pacote_do_jogo() or ""), "sem_retrato": fotos.sem_retrato, "erro_memoria": fotos.erro_memoria,
                  "situacao_barra": fotos.situacao_barra,
                  "provisorias": [s["nome"] for s in sims_na_pagina()
                                  if situacao_do_retrato(s["nome"]).startswith("foto da câmera por")],
                  "cache_ha_s": int(time.time() - fotos.cache_mudou_em) if fotos.cache_mudou_em else None,
                  "por_sim": {s["nome"]: ("número desconhecido (o mod ainda não informou)"
                                          if s["nome"] not in numeros_dos_moradores().values()
                                          else situacao_do_retrato(s["nome"]))
                              for s in sims_na_pagina()}},
        "seu_sim": ativo.get("nome"), "lote": descrever_lote(jogo.get("lote") or {}),
        "jogo_ha_s": int(time.time() - jogo["t"]) if jogo.get("t") else None,
        "twitch": twitch.situacao() if twitch else None,
    })


async def api_gerar(request):
    if not autorizado(request):
        return proibido()
    dados = await request.json()
    descricao = str(dados.get("descricao") or "").strip()[:MAX_CARACTERES]
    if descricao and bloqueado(descricao):
        return web.json_response({"erro": "🙈 Essa descrição foi barrada pelo filtro."}, status=400)
    if motor.gerando:
        return web.json_response({"erro": "Já tem uma casa sendo gerada."}, status=409)
    feed.por("aviso", texto="🏗️ Uma família nova está se mudando...")
    try:
        sims = await motor.nova_casa(gerador, descricao)
    except LimiteAtingido:
        return web.json_response({"erro": "O Gemini pediu uma pausa. Tente de novo em 1 minuto."}, status=503)
    except ErroCerebro as e:
        return web.json_response({"erro": f"Não consegui gerar a casa agora ({e})."}, status=503)
    feed.por("casa", sims=[ficha(s) for s in sims])
    if FOTOS_CAMERA:
        fotos.pedir([s["nome"] for s in sims])
    aviso = None if any(s.get("existente") for s in sims) else (
        "O jogo não informou o seu Sim nem o lote (mod desligado?). Ligue npcgen.auto e gere de novo.")
    return web.json_response({"ok": True, "sims": [s["nome"] for s in sims], "aviso": aviso})


async def api_refazer_fotos(request):
    """Refaz as fotos de todos, ou só dos Sims pedidos ({"sims": ["Ana"]})."""
    if not autorizado(request):
        return proibido()
    if not fotos.disponivel:
        return web.json_response({"erro": fotos.motivo}, status=503)
    try:
        pedidos = (await request.json() or {}).get("sims")
    except Exception:
        pedidos = None
    nomes = [s["nome"] for s in mundo.sims]
    if pedidos:
        nomes = [n for n in nomes if n in pedidos]
    if not nomes:
        return web.json_response({"erro": "Nenhum desses Sims mora na casa."}, status=400)
    fotos.pedir(nomes)
    return web.json_response({"ok": True, "sims": nomes})


async def api_testar_foto(request):
    """Print do recorte agora, para calibrar FOTO_TAMANHO e FOTO_SUBIR."""
    if not autorizado(request):
        return proibido()
    if not fotos.disponivel:
        return web.json_response({"erro": fotos.motivo}, status=503)
    destino = fotos.pasta / "_teste.jpg"
    try:
        await asyncio.to_thread(fotos.capturar_de_perto, destino)
    except JogoEscondido as e:
        return web.json_response({"erro": f"Não tirei o print: {e}. Deixe o jogo na frente e tente de novo."}, status=409)
    return web.json_response({"ok": True, "url": f"/fotos/_teste.jpg?v={int(time.time())}",
                              "tamanho": fotos.tamanho, "subir": fotos.subir})


# ---------- tarefas de fundo ----------

def situacao_do_retrato(nome: str) -> str:
    diag = fotos.diagnostico.get(nome, "ainda não conferido")
    if nome in fotos.da_barra and fotos.arquivo(nome).exists():
        return "recortado da barra da família (o retrato do arquivo entra quando o jogo for reaberto)"
    if nome in fotos.da_memoria and fotos.arquivo(nome).exists():
        return "retrato do jogo (lido da memória do jogo)"
    if fotos.arquivo(nome).exists() and (nome in fotos.provisorias or diag.startswith("ainda não")):
        return "foto da câmera por enquanto (o retrato do jogo entra quando o jogo for reaberto)"
    if fotos.sessao and nome in fotos.sessao:
        return "foto da câmera a caminho"
    return diag


def numeros_dos_moradores() -> dict[int, str]:
    """{número do Sim no jogo: nome} dos moradores atuais (o mod grava em jogo.json)."""
    nomes = {s["nome"] for s in mundo.sims}
    jogo = mundo.jogo_info() or {}
    ids = {}
    for m in jogo.get("moradores", []) + [jogo.get("sim_ativo") or {}]:
        if m.get("sim_id") and m.get("nome") in nomes:
            ids[int(m["sim_id"])] = m["nome"]
    for s in mundo.sims:
        if s.get("existente") and s.get("sim_id"):
            ids[int(s["sim_id"])] = s["nome"]
    return ids


def jogo_para_feed(cursor: dict) -> None:
    """Põe no feed o que o mod disse que aconteceu desde a última vez."""
    eventos = (mundo.estado_do_jogo() or {}).get("eventos", [])
    if cursor["n"] is None:  # ao ligar: não repete o que já passou
        cursor["n"] = eventos[-1]["n"] if eventos else 0
        return
    novos = [e for e in eventos if e.get("n", 0) > cursor["n"]]
    if not novos:
        return
    cursor["n"] = novos[-1]["n"]
    linhas = [l for l in (evento_do_jogo(e) for e in novos) if l]
    if linhas:
        feed.por("jogo", linhas=linhas)


async def rodadas():
    problema_avisado = None
    while True:
        await asyncio.sleep(RODADA_S)
        try:
            decisoes = await motor.talvez_rodar()
        except Exception:
            log.exception("Erro na rodada")
            decisoes = None
        if motor.problema != problema_avisado:
            if motor.problema:
                feed.por("aviso", texto=f"⏸️ Os Sims pararam: {motor.problema}.")
            elif problema_avisado:
                feed.por("aviso", texto="▶️ Os Sims voltaram a agir.")
            problema_avisado = motor.problema
        for d in decisoes or []:
            feed.por("diario", **diario(d))


async def fotos_automaticas():
    """Quem chega sem retrato do jogo ganha uma foto da câmera, sem ninguém
    precisar apertar nada. Cada Sim é tentado uma vez; o retrato do jogo
    substitui a foto quando o jogo for reaberto (fotos.vigiar_retratos)."""
    if not FOTOS_PROVISORIAS or not fotos.disponivel:
        return
    visto: dict[int, float] = {}
    tentado: set[int] = set()
    while True:
        await asyncio.sleep(4)
        try:
            agora = time.monotonic()
            ocupada = fotos.sessao is not None and time.time() - fotos.pedido_em < SESSAO_MAX_S
            faltam = []
            for sim_id, nome in numeros_dos_moradores().items():
                visto.setdefault(sim_id, agora)
                if sim_id in tentado or fotos.arquivo(nome).exists():
                    continue
                if agora - visto[sim_id] >= ESPERA_RETRATO_S:
                    faltam.append((sim_id, nome))
            if faltam and not ocupada:
                tentado.update(i for i, _ in faltam)
                fotos.pedir([n for _, n in faltam])
        except Exception:
            log.exception("Erro nas fotos automáticas")


async def acompanhar_jogo():
    cursor = {"n": None}
    while True:
        await asyncio.sleep(4)
        try:
            jogo_para_feed(cursor)
        except Exception:
            log.exception("Erro lendo o jogo")


# Abre /admin no navegador quando o servidor liga (ABRIR_ADMIN=0 desliga).
ABRIR_ADMIN = (os.getenv("ABRIR_ADMIN") or "1") != "0"


async def abrir_admin_no_navegador():
    await asyncio.sleep(1.5)  # o servidor só começa a atender depois do ao_iniciar
    try:
        import webbrowser
        await asyncio.to_thread(webbrowser.open, f"http://localhost:{PORTA}/admin")
    except Exception as e:
        log.info("Não consegui abrir o navegador (%s); abra http://localhost:%d/admin", e, PORTA)


async def ao_iniciar(app):
    app["tarefas"] = [asyncio.create_task(t) for t in (
        rodadas(), acompanhar_jogo(), fotos.rodar(lambda nome: feed.por("foto", sim=nome)),
        fotos.vigiar_retratos(numeros_dos_moradores, lambda nome: feed.por("foto", sim=nome)),
        fotos_automaticas())]
    if ABRIR_ADMIN:
        app["tarefas"].append(asyncio.create_task(abrir_admin_no_navegador()))
    global twitch
    from twitch import Twitch, configurado
    if configurado():
        twitch = Twitch(mundo.dados, entregar=entregar,
                        nomes_dos_sims=lambda: [s["nome"] for s in sims_na_pagina()],
                        feed_depois=feed.depois)
        app["tarefas"].append(asyncio.create_task(twitch.rodar()))
    await tunel.abrir()
    feed.por("aviso", texto="🤖 A casa está no ar. Escolha um ou mais Sims e mande uma mensagem.")
    log.info("Página da turma: http://localhost:%d  (rede local: http://%s:%d)", PORTA, ip_local(), PORTA)
    log.info("Quem conduz: http://localhost:%d/admin", PORTA)
    if not ADMIN_SENHA:
        log.info("Sem ADMIN_SENHA: /admin só abre neste computador (localhost), sem senha.")


async def ao_fechar(app):
    for t in app.get("tarefas", []):
        t.cancel()
    if twitch:
        await twitch.fechar()
    await tunel.fechar()


def criar_app() -> web.Application:
    app = web.Application(client_max_size=64 * 1024)
    app.add_routes([
        web.get("/", pagina), web.get("/admin", pagina_admin),
        web.get("/api/casa", api_casa), web.get("/api/feed", api_feed),
        web.post("/api/mensagem", api_mensagem),
        web.get("/api/admin/status", api_status), web.post("/api/admin/gerar", api_gerar),
        web.post("/api/admin/fotos", api_refazer_fotos), web.post("/api/admin/testar_foto", api_testar_foto),
        web.static("/fotos", fotos.pasta),
    ])
    app.on_startup.append(ao_iniciar)
    app.on_cleanup.append(ao_fechar)
    return app


if __name__ == "__main__":
    web.run_app(criar_app(), port=PORTA, print=None)
