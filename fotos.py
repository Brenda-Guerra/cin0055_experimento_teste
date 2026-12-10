"""Fotos dos moradores para a página.

O jeito principal: os retratos que o PRÓPRIO JOGO gera (os da barra da
família e das notificações), lidos de localthumbcache.package (veja
retratos.py). O servidor relê o arquivo de tempos em tempos e atualiza a
página quando aparece um retrato novo.

Reserva (botão em /admin): a câmera. O servidor pede as fotos (fotos_pedido.json); o mod aponta a câmera do jogo
para um Sim por vez e avisa (foto.json); aqui tiramos um print da tela,
recortamos o meio e respondemos (foto_ok.json) para o mod passar ao próximo.

Precisa de: pip install mss Pillow. O jogo tem que estar visível na tela
(não minimizado) durante a sessão de fotos.
"""
import asyncio
import logging
import os
import time
import uuid
from pathlib import Path

from mundo import escrever_json, ler_json, normalizar

log = logging.getLogger("fotos")
TITULO_JOGO = os.getenv("FOTO_JANELA") or ""  # vazio = acha sozinho ("The Sims™ 4", "The Sims 4"...)
# A comparação ignora ™, espaços e maiúsculas: "The Sims 4" também acha "The Sims™ 4".


def e_o_jogo(titulo: str) -> bool:
    """A janela do jogo se chama "The Sims™ 4" (com ™) no Windows; aceita variações."""
    import re
    so_letras = lambda x: re.sub(r"[^a-z0-9]", "", (x or "").lower())
    if TITULO_JOGO:
        return so_letras(TITULO_JOGO) in so_letras(titulo)
    return so_letras(titulo) == "thesims4"
# Retratos de Sims recém-criados recortados da barra da família na tela do jogo (barra.py).
LER_BARRA = (os.getenv("RETRATOS_DA_BARRA") or "1") != "0"
INTERVALO_BARRA_S = 10
# Retratos de Sims recém-criados lidos da memória do jogo (memoria.py).
LER_MEMORIA = (os.getenv("RETRATOS_DA_MEMORIA") or "0") == "1"  # testado: o jogo não guarda os retratos como JPEG na memória
INTERVALO_MEMORIA_S = 30  # entre uma leitura da memória e a próxima, enquanto faltar retrato
ESPERA_JANELA_S = 60  # quanto tempo a foto espera o jogo voltar para a frente


class JogoEscondido(Exception):
    """A janela do jogo não está na frente: o print pegaria outra coisa."""


def janela_do_jogo():
    """(left, top, width, height) da área do jogo na tela, ou None se não deu
    para saber (fora do Windows). Levanta JogoEscondido se o jogo existe mas
    outra janela está na frente, ou se ele está minimizado."""
    if os.name != "nt":
        return None
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    try:  # coordenadas em pixels reais, iguais às do print (telas com zoom de 125%, 150%...)
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        pass
    hwnd = _hwnd_do_jogo()
    if not hwnd:
        raise JogoEscondido("não achei a janela do The Sims 4 (o jogo está aberto? se o título da "
                            "janela for diferente, ponha um pedaço dele em FOTO_JANELA no .env)")
    if user32.IsIconic(hwnd) or user32.GetForegroundWindow() != hwnd:
        raise JogoEscondido("o jogo não está na frente da tela")
    rect = wintypes.RECT()
    user32.GetClientRect(hwnd, ctypes.byref(rect))
    canto = wintypes.POINT(0, 0)
    user32.ClientToScreen(hwnd, ctypes.byref(canto))
    return canto.x, canto.y, rect.right, rect.bottom


def print_da_janela():
    """Imagem da área do jogo mesmo com outra janela na frente (PrintWindow
    com PW_RENDERFULLCONTENT, que pega o que o DirectX desenha). Funciona com
    o jogo em janela ou tela cheia em janela; não funciona minimizado.
    Devolve None se não deu (aí só dá com o jogo na frente da tela)."""
    if os.name != "nt":
        return None
    import ctypes
    from ctypes import wintypes
    from PIL import Image
    user32, gdi32 = ctypes.windll.user32, ctypes.windll.gdi32
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        pass
    hwnd = _hwnd_do_jogo()
    if not hwnd or user32.IsIconic(hwnd):
        return None
    rect = wintypes.RECT()
    user32.GetClientRect(hwnd, ctypes.byref(rect))
    w, h = rect.right, rect.bottom
    if w <= 0 or h <= 0:
        return None
    user32.GetDC.restype = wintypes.HDC
    gdi32.CreateCompatibleDC.restype = wintypes.HDC
    gdi32.CreateCompatibleBitmap.restype = wintypes.HBITMAP
    gdi32.SelectObject.restype = wintypes.HGDIOBJ
    tela_dc = user32.GetDC(hwnd)
    mem_dc = gdi32.CreateCompatibleDC(tela_dc)
    bmp = gdi32.CreateCompatibleBitmap(tela_dc, w, h)
    antigo = gdi32.SelectObject(mem_dc, bmp)
    try:
        ok = user32.PrintWindow(wintypes.HWND(hwnd), mem_dc, 1 | 2)  # só a área do jogo + conteúdo do DirectX
        if not ok:
            return None

        class BITMAPINFOHEADER(ctypes.Structure):
            _fields_ = [("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG), ("biHeight", wintypes.LONG),
                        ("biPlanes", wintypes.WORD), ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
                        ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", wintypes.LONG),
                        ("biYPelsPerMeter", wintypes.LONG), ("biClrUsed", wintypes.DWORD), ("biClrImportant", wintypes.DWORD)]
        bih = BITMAPINFOHEADER()
        bih.biSize, bih.biWidth, bih.biHeight = ctypes.sizeof(bih), w, -h  # de cima para baixo
        bih.biPlanes, bih.biBitCount = 1, 32
        buf = ctypes.create_string_buffer(w * h * 4)
        gdi32.GetDIBits(mem_dc, bmp, 0, h, buf, ctypes.byref(bih), 0)
        img = Image.frombuffer("RGB", (w, h), buf.raw, "raw", "BGRX", 0, 1)
    finally:
        gdi32.SelectObject(mem_dc, antigo)
        gdi32.DeleteObject(bmp)
        gdi32.DeleteDC(mem_dc)
        user32.ReleaseDC(hwnd, tela_dc)
    # Alguns drivers devolvem tudo preto: aí não serve.
    pequena = img.convert("L").resize((64, 36))
    if max(pequena.getdata()) < 12:
        return None
    return img


def _hwnd_do_jogo():
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    achadas = []
    ENUM = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def olhar(hwnd, _):
        tamanho = user32.GetWindowTextLengthW(hwnd)
        if tamanho and user32.IsWindowVisible(hwnd):
            buf = ctypes.create_unicode_buffer(tamanho + 1)
            user32.GetWindowTextW(hwnd, buf, tamanho + 1)
            if e_o_jogo(buf.value):
                achadas.append(hwnd)
        return True
    user32.EnumWindows(ENUM(olhar), 0)
    return achadas[0] if achadas else None


def trazer_jogo_para_frente() -> bool:
    """Põe a janela do jogo na frente (o Windows só deixa depois de uma
    tecla; um Alt solto não faz nada no jogo). Devolve se conseguiu."""
    if os.name != "nt":
        return False
    import ctypes
    user32 = ctypes.windll.user32
    hwnd = _hwnd_do_jogo()
    if not hwnd:
        return False
    if user32.GetForegroundWindow() == hwnd and not user32.IsIconic(hwnd):
        return True
    ALT = 0x12
    user32.keybd_event(ALT, 0, 0, 0)
    user32.keybd_event(ALT, 0, 2, 0)  # 2 = soltar
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, 9)  # 9 = restaurar
    user32.SetForegroundWindow(hwnd)
    time.sleep(0.5)
    return user32.GetForegroundWindow() == hwnd


def _mouse():
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.windll.user32

    def onde():
        p = wintypes.POINT()
        user32.GetCursorPos(ctypes.byref(p))
        return p.x, p.y

    def ir(x, y):
        user32.SetCursorPos(int(x), int(y))

    def rolar(cliques):
        """Roda a rodinha do mouse: positivo aproxima (zoom), negativo afasta."""
        passo = 1 if cliques > 0 else -1
        for _ in range(abs(int(cliques))):
            user32.mouse_event(0x0800, 0, 0, 120 * passo, 0)  # 0x0800 = rodinha
            time.sleep(0.04)
    return onde, ir, rolar


def _num(nome: str, padrao: float) -> float:
    try:
        return float(os.getenv(nome) or padrao)
    except ValueError:
        return padrao


class Fotos:
    def __init__(self, troca: Path, pasta: Path):
        self.troca = Path(troca)
        self.pasta = Path(pasta)
        self.pasta.mkdir(parents=True, exist_ok=True)
        # Ajustes do recorte (dá para calibrar na página de administração):
        self.monitor = int(_num("FOTO_MONITOR", 1))    # 1 = monitor principal
        self.tamanho = _num("FOTO_TAMANHO", 0.45)      # altura do recorte, em fração da altura da tela
        self.subir = _num("FOTO_SUBIR", 0.10)          # quanto o recorte sobe do centro (o rosto fica acima)
        self.espera = _num("FOTO_ESPERA", 1.5)         # segundos para a câmera chegar no Sim
        self.zoom = int(_num("FOTO_ZOOM", 25))         # cliques da rodinha para aproximar (0 = não mexe)
        # Recorte quando a câmera aproxima (o Sim ocupa bem mais da tela):
        self.tamanho_perto = _num("FOTO_PERTO_TAMANHO", 0.75)
        self.subir_perto = _num("FOTO_PERTO_SUBIR", 0.05)
        self.espera_zoom = _num("FOTO_ESPERA_ZOOM", 1.5)  # segundos para o zoom terminar
        self.disponivel, self.motivo = self._checar()
        self._visto = None  # (pedido, seq) do último aviso do mod já atendido
        self.sessao = None  # nomes que faltam na sessão atual (para a página de administração)
        self.aviso = None   # ex.: "volte para o jogo" (a página de administração mostra)
        self.sem_retrato: list[str] = []  # moradores que o jogo ainda não retratou
        self.diagnostico: dict[str, str] = {}  # nome -> situação do retrato (página /admin)
        self.cache_mudou_em: float | None = None
        self.pedido_em = 0.0
        self._proxima_memoria = 0.0
        self._proxima_barra = 0.0
        self._tamanhos: dict = {}
        self.situacao_barra: str | None = None
        self.da_barra: set[str] = set()  # retratos recortados da barra (até o arquivo do jogo ter)
        self.erro_memoria: str | None = None
        self.da_memoria: set[str] = set()  # retratos lidos da memória (o arquivo do jogo ainda não tem)
        self.provisorias: set[str] = set()  # fotos da câmera, até o retrato do jogo chegar

    @staticmethod
    def _checar():
        """A câmera precisa de mss e Pillow; os retratos do jogo, só de Pillow."""
        try:
            import mss  # noqa: F401
            from PIL import Image  # noqa: F401
            return True, ""
        except ImportError as e:
            return False, f"falta instalar: pip install mss Pillow ({e.name})"

    # ---------- arquivos ----------

    def arquivo(self, nome: str) -> Path:
        return self.pasta / f"{normalizar(nome).replace(' ', '_')}.png"

    def url(self, nome: str) -> str | None:
        a = self.arquivo(nome)
        return f"/fotos/{a.name}?v={int(a.stat().st_mtime)}" if a.exists() else None

    def pequena(self, nome: str) -> bool:
        """A foto é pequena (o rosto quadrado de 96 px do arquivo, ou um
        recorte da barra)? A página mostra essas num medalhão, sem esticar."""
        a = self.arquivo(nome)
        if not a.exists():
            return False
        chave = (str(a), a.stat().st_mtime)
        if chave not in self._tamanhos:
            try:
                from PIL import Image
                with Image.open(a) as img:
                    self._tamanhos[chave] = img.size
            except Exception:
                self._tamanhos[chave] = (0, 0)
        w, h = self._tamanhos[chave]
        return nome in self.da_barra or w < 200

    def fotos_atuais(self, nomes: list[str]) -> list[dict]:
        return [{"nome": n, "foto": self.url(n), "pequena": self.pequena(n)} for n in nomes]

    def pedir(self, nomes: list[str]) -> None:
        """Pede ao mod uma sessão de fotos destes Sims."""
        if not self.disponivel:
            log.warning("Fotos desligadas: %s", self.motivo)
            return
        escrever_json(self.troca / "fotos_pedido.json", {"id": uuid.uuid4().hex, "sims": nomes, "t": time.time()})
        self.sessao = list(nomes)
        self.pedido_em = time.time()
        log.info("Fotos pedidas ao jogo: %s", ", ".join(nomes))

    # ---------- print da tela ----------

    def capturar_de_perto(self, destino: Path) -> Path:
        """Aproxima a câmera (rodinha do mouse no meio do jogo, onde a câmera
        pôs o Sim), tira o mouse de cima do Sim (para ele não ficar com o
        contorno de seleção), fotografa e devolve a câmera e o mouse."""
        area = janela_do_jogo()  # levanta JogoEscondido se o jogo não estiver na frente
        if not area or self.zoom <= 0:
            return self.capturar(destino)
        onde, ir, rolar = _mouse()
        antes = onde()
        meio = (area[0] + area[2] // 2, area[1] + area[3] // 2)
        try:
            ir(*meio)
            rolar(self.zoom)
            ir(area[0] + area[2] * 0.06, area[1] + area[3] * 0.5)  # um canto de chão, longe do Sim
            time.sleep(self.espera_zoom)
            return self.capturar(destino, self.tamanho_perto, self.subir_perto)
        finally:
            ir(*meio)
            rolar(-self.zoom)
            ir(*antes)

    def capturar(self, destino: Path, tamanho: float | None = None, subir: float | None = None) -> Path:
        """Print da janela do jogo (ou do monitor), recorte em retrato um pouco
        acima do centro (onde a câmera põe o Sim), reduzido para 300x400."""
        import mss
        from PIL import Image
        area = janela_do_jogo()  # só o jogo (no Windows); levanta JogoEscondido
        with mss.mss() as tela:
            if area:
                regiao = {"left": area[0], "top": area[1], "width": area[2], "height": area[3]}
            else:
                monitores = tela.monitors
                regiao = monitores[self.monitor] if self.monitor < len(monitores) else monitores[1]
            shot = tela.grab(regiao)
            img = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
        largura, altura = img.size
        tamanho = self.tamanho if tamanho is None else tamanho
        subir = self.subir if subir is None else subir
        alto = int(altura * tamanho)          # recorte em retrato (3:4), como os cartões da página
        largo = int(alto * 3 / 4)
        cx, cy = largura // 2, int(altura / 2 - altura * subir)
        caixa = (max(0, cx - largo // 2), max(0, cy - alto // 2),
                 min(largura, cx + largo // 2), min(altura, cy + alto // 2))
        foto = img.crop(caixa).resize((300, 400))
        foto.save(destino, "PNG")
        return destino

    # ---------- retratos do próprio jogo ----------

    def pacote_do_jogo(self) -> Path | None:
        """localthumbcache.package: fica na pasta do The Sims 4, dois níveis
        acima da pasta de troca (Mods/npcgen/troca)."""
        candidatos = []
        if len(self.troca.parents) >= 3:
            candidatos.append(self.troca.parents[2] / "localthumbcache.package")
        try:
            from retratos import achar_pasta_sims
            pasta = achar_pasta_sims()
            if pasta:
                candidatos.append(pasta / "localthumbcache.package")
        except Exception:
            pass
        return next((c for c in candidatos if c.exists()), None)

    def _esquecer_fotos_de_outros(self, ids: dict[int, str]) -> None:
        """Nomes se repetem entre famílias: se 'Ana' agora é outro Sim (outro
        número), a foto da Ana antiga é apagada antes de qualquer coisa."""
        import json as _json
        registro = self.pasta / "de_quem.json"
        try:
            dono = _json.loads(registro.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            dono = {}
        for sim_id, nome in ids.items():
            if dono.get(nome) not in (None, sim_id):
                self.arquivo(nome).unlink(missing_ok=True)
                log.info("Foto antiga de %s descartada (agora é outro Sim).", nome)
            dono[nome] = sim_id
        registro.write_text(_json.dumps(dono), encoding="utf-8")

    def atualizar_retratos(self, ids: dict[int, str]) -> list[str]:
        """Põe na pasta de fotos os retratos do jogo dos Sims (número -> nome).
        Devolve os nomes cuja foto mudou."""
        import hashlib
        import io as _io
        from retratos import extrair
        pacote = self.pacote_do_jogo()
        if pacote is None or not ids:
            return []
        self._esquecer_fotos_de_outros(ids)
        mudaram = []
        diag: dict[str, str] = {}
        imagens = extrair(pacote, ids, diag)
        self.diagnostico = diag
        for nome, img in imagens.items():
            buf = _io.BytesIO()
            img.save(buf, "PNG")
            novo = buf.getvalue()
            destino = self.arquivo(nome)
            if destino.exists() and hashlib.md5(destino.read_bytes()).digest() == hashlib.md5(novo).digest():
                continue
            destino.write_bytes(novo)
            self.provisorias.discard(nome)
            self.da_memoria.discard(nome)
            self.da_barra.discard(nome)
            mudaram.append(nome)
        return mudaram

    async def vigiar_retratos(self, ids_fn, ao_salvar, intervalo: float = 5) -> None:
        """Relê o cache do jogo quando ele muda, quando chega morador novo e,
        enquanto faltar o retrato de alguém, a cada `intervalo` segundos.
        Um arquivo só conta como lido depois de lido com sucesso (o jogo pode
        estar no meio de uma gravação; aí tenta de novo na volta seguinte)."""
        lido = (None, None)
        while True:
            await asyncio.sleep(intervalo)
            try:
                pacote = self.pacote_do_jogo()
                ids = ids_fn()
                if pacote is None or not ids:
                    continue
                chave = (pacote.stat().st_mtime, tuple(sorted(ids)))
                faltando = any(not self.arquivo(n).exists() for n in ids.values())
                if chave == lido and not faltando:
                    continue
                self.cache_mudou_em = chave[0]
                mudaram = await asyncio.to_thread(self.atualizar_retratos, ids)
                lido = chave
                for nome in mudaram:
                    log.info("Retrato do jogo para %s.", nome)
                    ao_salvar(nome)
                self.sem_retrato = [n for n in ids.values() if not self.arquivo(n).exists()]
                if self.sem_retrato and LER_BARRA and time.monotonic() >= self._proxima_barra:
                    self._proxima_barra = time.monotonic() + INTERVALO_BARRA_S
                    faltam = {i: n for i, n in ids.items() if n in self.sem_retrato}
                    for nome in await asyncio.to_thread(self.retratos_da_barra, faltam):
                        log.info("Retrato de %s recortado da barra da família.", nome)
                        ao_salvar(nome)
                    self.sem_retrato = [n for n in ids.values() if not self.arquivo(n).exists()]
                if self.sem_retrato and time.monotonic() >= self._proxima_memoria:
                    faltam = {i: n for i, n in ids.items() if n in self.sem_retrato}
                    for nome in await asyncio.to_thread(self.retratos_da_memoria, faltam):
                        log.info("Retrato de %s lido da memória do jogo.", nome)
                        ao_salvar(nome)
                    self.sem_retrato = [n for n in ids.values() if not self.arquivo(n).exists()]
                    self._proxima_memoria = time.monotonic() + INTERVALO_MEMORIA_S
            except Exception as e:  # arquivo pela metade, em uso etc.: tenta de novo já
                log.debug("Retratos: tento de novo (%s: %s)", type(e).__name__, e)

    def retratos_da_barra(self, faltam: dict[int, str]) -> list[str]:
        """Recorta os retratos que faltam da barra da família, na tela do jogo
        (barra.py). Só quando o jogo está na frente da tela; senão tenta depois."""
        import shutil
        import tempfile
        if not self.disponivel or not faltam:
            return []
        tela = None
        fonte = "tela (jogo na frente)"
        try:
            tela = print_da_janela()  # pega o jogo mesmo atrás de outra janela
            if tela is not None:
                fonte = "janela do jogo, mesmo coberta"
        except Exception as e:
            log.debug("PrintWindow falhou: %s", e)
        area = None
        if tela is None:
            try:
                area = janela_do_jogo()
            except JogoEscondido as e:
                self.situacao_barra = f"esperando o jogo ficar na frente da tela ({e})"
                return []
        jogo = ler_json(self.troca / "jogo.json", {}) or {}
        na_barra = [m for m in jogo.get("barra", []) if m.get("sim_id")]
        ordem = [int(m["sim_id"]) for m in na_barra]
        if not ordem:
            self.situacao_barra = "o mod ainda não informou a ordem da família (reinicie o jogo com o mod novo)"
            return []
        import mss
        from PIL import Image
        import barra
        import retratos
        if tela is None:
            with mss.mss() as sct:
                regiao = ({"left": area[0], "top": area[1], "width": area[2], "height": area[3]} if area
                          else sct.monitors[self.monitor if self.monitor < len(sct.monitors) else 1])
                shot = sct.grab(regiao)
                tela = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
        pacote = self.pacote_do_jogo()
        if pacote is None:
            return []
        copia = Path(tempfile.mkdtemp()) / "localthumbcache.package"
        try:
            shutil.copy2(pacote, copia)
            dados = copia.read_bytes()
        finally:
            shutil.rmtree(copia.parent, ignore_errors=True)
        mapa = retratos.mapa_retratos(dados)
        conhecidos = {}
        for i in ordem:
            if i in mapa and i not in faltam:
                rosto = barra.rosto_do_arquivo(dados, mapa[i])
                if rosto is not None:
                    conhecidos[i] = rosto
        if not conhecidos:
            self.situacao_barra = "nenhum Sim da família tem retrato no arquivo para servir de referência"
            return []
        diag = Path(__file__).resolve().parent / "retratos_diagnostico" / "barra.png"
        nomes = {int(m["sim_id"]): m.get("nome") for m in na_barra}
        # A barra do jogo vai do mais velho para o mais novo; a ordem da família fica de reserva.
        por_idade = barra.ordem_por_idade(ordem, self._idades(na_barra, jogo))
        ordens = [o for o in (por_idade, ordem) if o]
        imagens, self.situacao_barra = barra.recortar_da_barra(tela, ordens, conhecidos, faltam, diag, nomes,
                                                               self._rostos_modelo(pacote, dados, mapa, set(faltam)))
        self.situacao_barra += f" (print da {fonte})"
        salvos = []
        for nome, img in imagens.items():
            img.save(self.arquivo(nome), "PNG")
            self.da_barra.add(nome)
            self.diagnostico[nome] = "recortado da barra da família (o retrato do arquivo entra ao reabrir o jogo)"
            salvos.append(nome)
        return salvos

    def _idades(self, na_barra: list[dict], jogo: dict) -> dict[int, str]:
        """{número: idade} dos Sims da barra: a que o mod informa (mod novo),
        senão a do seu Sim (jogo.json) ou a da ficha gerada (casa.json, pelo nome)."""
        fichas = {f.get("nome"): f for f in (ler_json(self.troca / "casa.json", {}) or {}).get("sims", [])}
        ativo = jogo.get("sim_ativo") or {}
        idades = {}
        for m in na_barra:
            i = int(m["sim_id"])
            idade = m.get("idade")
            if not idade and ativo.get("sim_id") and int(ativo["sim_id"]) == i:
                idade = ativo.get("idade")
            if not idade:
                f = fichas.get(m.get("nome")) or {}
                if not f.get("sim_id") or int(f["sim_id"]) == i:
                    idade = f.get("idade")
            if idade:
                idades[i] = idade
        return idades

    def _rostos_modelo(self, pacote: Path, dados: bytes, mapa: dict, fora: set, maximo: int = 60) -> list:
        """Rostos de vários Sims do arquivo (para reconhecer 'tem um rosto aqui'
        na barra). Guardados até o arquivo mudar."""
        import barra
        chave = (str(pacote), pacote.stat().st_mtime)
        if getattr(self, "_modelos", (None,))[0] != chave:
            rostos = []
            for i, entradas in mapa.items():
                if i in fora:
                    continue
                r = barra.rosto_do_arquivo(dados, entradas)
                if r is not None:
                    rostos.append(r)
                if len(rostos) >= maximo:
                    break
            self._modelos = (chave, rostos)
        return self._modelos[1]

    def retratos_da_memoria(self, ids: dict[int, str]) -> list[str]:
        """Sims recém-criados: o jogo já desenhou o retrato (barra da família,
        relacionamentos), mas só grava no arquivo ao fechar. Lemos da memória
        do jogo (memoria.py). Devolve os nomes que ganharam foto."""
        if not LER_MEMORIA or os.name != "nt" or not ids:
            return []
        from memoria import retratos_da_memoria
        diag: dict[str, str] = {}
        try:
            imagens = retratos_da_memoria(ids, diagnostico=diag)
        except Exception as e:
            self.erro_memoria = f"{type(e).__name__}: {e}"
            log.warning("Não consegui ler a memória do jogo: %s", self.erro_memoria)
            return []
        self.erro_memoria = None
        for nome, d in diag.items():
            self.diagnostico[nome] = d
        salvos = []
        for nome, img in imagens.items():
            img.save(self.arquivo(nome), "PNG")
            self.da_memoria.add(nome)
            salvos.append(nome)
        return salvos

    async def rodar(self, ao_salvar) -> None:
        """Fica olhando o foto.json do mod. `ao_salvar(nome)` avisa a página."""
        if not self.disponivel:
            log.warning("Sem fotos dos Sims: %s", self.motivo)
            return
        while True:
            await asyncio.sleep(0.4)
            try:
                aviso = ler_json(self.troca / "foto.json", {}) or {}
                chave = (aviso.get("pedido"), aviso.get("seq"))
                if not aviso.get("pedido") or chave == self._visto:
                    continue
                pedido = (ler_json(self.troca / "fotos_pedido.json", {}) or {}).get("id")
                if aviso["pedido"] != pedido:
                    continue  # aviso de uma sessão antiga
                self._visto = chave
                if aviso.get("fim"):
                    self.sessao = None
                    log.info("Sessão de fotos terminada.")
                    continue
                nome = aviso["sim"]
                await asyncio.sleep(self.espera)  # a câmera ainda está chegando
                salvou = await self._tirar(nome)
                escrever_json(self.troca / "foto_ok.json", {"pedido": aviso["pedido"], "seq": aviso["seq"]})
                if self.sessao and nome in self.sessao:
                    self.sessao.remove(nome)
                if salvou:
                    log.info("Foto de %s salva.", nome)
                    ao_salvar(nome)
            except Exception:
                log.exception("Erro na sessão de fotos")
                await asyncio.sleep(2)

    async def _tirar(self, nome: str) -> bool:
        """Tira a foto; se o jogo não estiver na frente, espera ele voltar."""
        limite = time.monotonic() + ESPERA_JANELA_S
        try:
            await asyncio.to_thread(trazer_jogo_para_frente)
        except Exception as e:
            log.debug("Não consegui trazer o jogo para a frente: %s", e)
        while True:
            try:
                await asyncio.to_thread(self.capturar_de_perto, self.arquivo(nome))
                self.provisorias.add(nome)
                self.aviso = None
                return True
            except JogoEscondido as e:
                if time.monotonic() > limite:
                    self.aviso = f"A foto de {nome} ficou para depois: {e}."
                    log.warning(self.aviso)
                    return False
                if not self.aviso or "Volte" not in self.aviso:
                    log.info("Foto de %s esperando: %s", nome, e)
                self.aviso = f"Volte para a janela do jogo: a foto de {nome} está esperando ({e})."
                await asyncio.sleep(1)
