"""Retratos lidos da MEMÓRIA do jogo, enquanto ele está aberto.

O jogo desenha o retrato de um Sim assim que ele é criado (barra da família,
relacionamentos), mas só grava esse retrato no localthumbcache.package quando
é fechado. Até lá, o retrato fica na memória do jogo, no mesmo formato do
arquivo: um JPEG com a transparência num segmento "ALFA" e, num índice,
o número do Sim seguido da chave da imagem.

Aqui lemos a memória do processo do jogo (só leitura, como um antivírus ou
um depurador faria; nada é alterado) e procuramos:
  1. os JPEGs com "ALFA" (os retratos);
  2. os registros do índice: número do Sim + 12 bytes -> chave da imagem;
  3. o que liga a chave ao JPEG. Testamos três jeitos, e o relatório diz
     qual funcionou:
       A. a chave aparece logo antes do JPEG;
       B. perto de onde a chave aparece há um ponteiro para o JPEG;
       C. o número do Sim aparece logo antes do JPEG.

    python memoria.py      (com o jogo aberto, na casa da família)

Gera retratos_diagnostico/memoria/ (relatório e imagens). O servidor usa
retratos_da_memoria() para quem ainda não tem retrato no arquivo.
"""
import bisect
import io
import struct
import time
from collections import defaultdict
from pathlib import Path

from retratos import TIPO_BUSTO, TIPO_ROSTO, abrir_imagem, melhor_entre

MARCAS = {struct.pack("<I", TIPO_BUSTO): TIPO_BUSTO, struct.pack("<I", TIPO_ROSTO): TIPO_ROSTO}
INICIO_JPEG = b"\xff\xd8\xff\xe0\x00\x10JFIF"
PEDACO = 32 * 1024 * 1024
SOBRA = 64            # sobreposição entre pedaços, para não perder o que cai na emenda
JANELA = 1024         # quanto olhar antes do JPEG (jeitos A e C)
PERTO = 256           # quanto olhar em volta da chave (jeito B)
MAX_JPEG = 512 * 1024


# ---------- acesso à memória ----------

class Memoria:
    """Interface: regioes() -> [(início, tamanho)], ler(endereço, n) -> bytes ou None."""

    def regioes(self):
        raise NotImplementedError

    def ler(self, endereco: int, n: int):
        raise NotImplementedError

    def fechar(self):
        pass


class ProcessoWindows(Memoria):
    def __init__(self, pid: int):
        import ctypes
        from ctypes import wintypes
        self.ct = ctypes
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.OpenProcess.restype = wintypes.HANDLE
        k.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
        k.VirtualQueryEx.restype = ctypes.c_size_t
        k.VirtualQueryEx.argtypes = (wintypes.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t)
        k.ReadProcessMemory.restype = wintypes.BOOL
        k.ReadProcessMemory.argtypes = (wintypes.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t,
                                        ctypes.POINTER(ctypes.c_size_t))
        k.CloseHandle.argtypes = (wintypes.HANDLE,)
        self.k = k
        self.h = k.OpenProcess(0x0400 | 0x0010, False, pid)  # consultar + ler memória
        if not self.h:
            raise PermissionError(f"o Windows não deixou ler a memória do jogo (erro {ctypes.get_last_error()}); "
                                  "rode o servidor no mesmo usuário do jogo, ou como administrador")
        self.buf = ctypes.create_string_buffer(PEDACO + SOBRA)

    def regioes(self):
        ct = self.ct

        class MBI(ct.Structure):
            _fields_ = [("BaseAddress", ct.c_ulonglong), ("AllocationBase", ct.c_ulonglong),
                        ("AllocationProtect", ct.c_ulong), ("_a1", ct.c_ulong),
                        ("RegionSize", ct.c_ulonglong), ("State", ct.c_ulong),
                        ("Protect", ct.c_ulong), ("Type", ct.c_ulong), ("_a2", ct.c_ulong)]
        mbi = MBI()
        endereco = 0
        legiveis = {0x02, 0x04, 0x08, 0x20, 0x40, 0x80}
        while endereco < 0x7FFFFFFF0000:
            if not self.k.VirtualQueryEx(self.h, ct.c_void_p(endereco), ct.byref(mbi), ct.sizeof(mbi)):
                break
            if (mbi.State == 0x1000 and (mbi.Protect & 0xFF) in legiveis and not mbi.Protect & 0x100
                    and mbi.Type in (0x20000, 0x40000)):  # memória do programa (heap) e mapeada
                yield mbi.BaseAddress, mbi.RegionSize
            endereco = mbi.BaseAddress + max(mbi.RegionSize, 0x1000)

    def ler(self, endereco: int, n: int):
        ct = self.ct
        buf = self.buf if n <= len(self.buf) else ct.create_string_buffer(n)
        lido = ct.c_size_t(0)
        if not self.k.ReadProcessMemory(self.h, ct.c_void_p(endereco), buf, n, ct.byref(lido)) and not lido.value:
            return None
        return ct.string_at(buf, lido.value)  # só o que foi lido (buf.raw copiaria o buffer inteiro)

    def fechar(self):
        if self.h:
            self.k.CloseHandle(self.h)
            self.h = None


def pid_do_jogo() -> int | None:
    """Número do processo do jogo: pela janela e, se não der, pelo nome do executável."""
    import ctypes
    from ctypes import wintypes
    try:
        from fotos import _hwnd_do_jogo
        hwnd = _hwnd_do_jogo()
        if hwnd:
            pid = wintypes.DWORD()
            ctypes.windll.user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if pid.value:
                return pid.value
    except Exception:
        pass

    class PE(ctypes.Structure):
        _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD), ("th32ProcessID", wintypes.DWORD),
                    ("th32DefaultHeapID", ctypes.c_void_p), ("th32ModuleID", wintypes.DWORD),
                    ("cntThreads", wintypes.DWORD), ("th32ParentProcessID", wintypes.DWORD),
                    ("pcPriClassBase", ctypes.c_long), ("dwFlags", wintypes.DWORD),
                    ("szExeFile", ctypes.c_wchar * 260)]
    k = ctypes.WinDLL("kernel32")
    k.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    k.CreateToolhelp32Snapshot.argtypes = (wintypes.DWORD, wintypes.DWORD)
    k.Process32FirstW.argtypes = k.Process32NextW.argtypes = (wintypes.HANDLE, ctypes.c_void_p)
    k.CloseHandle.argtypes = (wintypes.HANDLE,)
    snap = k.CreateToolhelp32Snapshot(0x2, 0)
    pe = PE()
    pe.dwSize = ctypes.sizeof(PE)
    achado = None
    ok = k.Process32FirstW(snap, ctypes.byref(pe))
    while ok:
        if pe.szExeFile.lower().startswith("ts4"):
            achado = pe.th32ProcessID
            break
        ok = k.Process32NextW(snap, ctypes.byref(pe))
    k.CloseHandle(snap)
    return achado


def abrir_jogo() -> Memoria:
    import os
    if os.name != "nt":
        raise OSError("ler a memória do jogo só funciona no Windows")
    pid = pid_do_jogo()
    if not pid:
        raise OSError("o jogo não está aberto")
    return ProcessoWindows(pid)


# ---------- procurar ----------

def varrer(mem: Memoria, ids: set[int]) -> dict:
    """Uma passada pela memória. Devolve:
    registros: [(sim_id, chave16, endereço)]  (número do Sim e, 12 bytes depois, a chave)
    chaves:    {chave16: [endereços]}         (onde cada chave de retrato aparece)
    jpegs:     [endereço]                     (início de cada JPEG com ALFA)"""
    registros, jpegs = [], []
    chaves: dict[bytes, list[int]] = defaultdict(list)
    lidos = 0
    for base, tamanho in mem.regioes():
        pos = 0
        while pos < tamanho:
            n = min(PEDACO, tamanho - pos)
            dados = mem.ler(base + pos, n + (SOBRA if pos + n < tamanho else 0))
            if not dados:
                pos += n
                continue
            lidos += len(dados)
            fim_util = min(len(dados), n)  # o que está na sobra é visto no próximo pedaço
            # Cada coisa é contada no pedaço onde ela COMEÇA (a sobra só completa).
            for marca in MARCAS:
                p = dados.find(marca)
                while 0 <= p <= len(dados) - 16:
                    chave = dados[p:p + 16]
                    if p < fim_util:
                        lista = chaves[chave]
                        if len(lista) < 16:
                            lista.append(base + pos + p)
                    if 12 <= p < fim_util + 12:  # registro: número do Sim 12 bytes antes da chave
                        sim_id = struct.unpack_from("<Q", dados, p - 12)[0]
                        if sim_id in ids:
                            registros.append((sim_id, chave, base + pos + p - 12))
                    p = dados.find(marca, p + 1)
            q = dados.find(b"ALFA")
            while q >= 0:
                inicio = q - 24
                if 0 <= inicio < fim_util and dados[q - 4:q - 2] == b"\xff\xe0" and dados[inicio:inicio + 10] == INICIO_JPEG:
                    jpegs.append(base + pos + inicio)
                q = dados.find(b"ALFA", q + 1)
            pos += n
    return {"registros": registros, "chaves": chaves, "jpegs": sorted(set(jpegs)), "lidos": lidos}


def ler_jpeg(mem: Memoria, inicio: int) -> bytes | None:
    """O JPEG inteiro a partir do início: pula o segmento ALFA (o PNG dentro
    dele pode ter qualquer byte) e vai até o fim da imagem (FF D9)."""
    dados = mem.ler(inicio, MAX_JPEG)
    if not dados or not dados.startswith(INICIO_JPEG):
        return None
    i = dados.find(b"ALFA", 0, 64)
    depois = 0
    if i >= 0:
        seg = struct.unpack(">H", dados[i - 2:i])[0]
        alfa = struct.unpack(">I", dados[i + 4:i + 8])[0]
        depois = max(i - 2 + seg, i + 8 + alfa)
    fim = dados.find(b"\xff\xd9", depois)
    return dados[:fim + 2] if fim > 0 else None


def ligar(mem: Memoria, achado: dict, ids: set[int]) -> dict:
    """{sim_id: [(chave ou None, jeito, início do JPEG)]}"""
    chaves_do_sim: dict[bytes, int] = {}
    for sim_id, chave, _ in achado["registros"]:
        chaves_do_sim[chave] = sim_id
    jpegs = achado["jpegs"]
    ligados: dict[int, list] = defaultdict(list)
    vistos = set()

    def por(sim_id, chave, jeito, inicio):
        if (sim_id, inicio) not in vistos:
            vistos.add((sim_id, inicio))
            ligados[sim_id].append((chave, jeito, inicio))

    # A e C: a chave, ou o número do Sim, logo antes do JPEG. Vale o mais
    # perto: o que estiver mais longe pode ser o cabeçalho da imagem anterior.
    ids_bytes = {struct.pack("<Q", i): i for i in ids}
    for inicio in jpegs:
        comeco = max(0, inicio - JANELA)
        antes = mem.ler(comeco, inicio - comeco) or b""
        # não passar do fim do JPEG anterior
        j = bisect.bisect_left(jpegs, inicio) - 1
        if j >= 0 and jpegs[j] >= comeco:
            antes = antes[jpegs[j] - comeco + 24:]
        melhor = None
        for chave, sim_id in chaves_do_sim.items():
            p = antes.rfind(chave)
            if p >= 0 and (melhor is None or p > melhor[0]):
                melhor = (p, sim_id, chave, "A")
        if melhor is None:
            for b, sim_id in ids_bytes.items():
                p = antes.rfind(b)
                if p >= 0 and (melhor is None or p > melhor[0]):
                    melhor = (p, sim_id, None, "C")
        if melhor:
            por(melhor[1], melhor[2], melhor[3], inicio)

    # B: ponteiro para o JPEG perto de onde a chave aparece
    for chave, sim_id in chaves_do_sim.items():
        for endereco in achado["chaves"].get(chave, []):
            ini = endereco - PERTO
            janela = mem.ler(ini, 2 * PERTO) or b""
            perto = None  # só o ponteiro mais perto da chave: os outros são de registros vizinhos
            for k in range((-ini) % 8, len(janela) - 7, 8):
                valor = struct.unpack_from("<Q", janela, k)[0]
                # o primeiro JPEG que começa no ponteiro ou logo depois dele (cabeçalho antes da imagem)
                j = bisect.bisect_left(jpegs, valor - 64)
                if j < len(jpegs) and valor - 64 <= jpegs[j] <= valor + JANELA:
                    dist = abs(ini + k - endereco)
                    if perto is None or dist < perto[0]:
                        perto = (dist, jpegs[j])
            if perto:
                por(sim_id, chave, "B", perto[1])
    return ligados


def _entrada(chave: bytes | None, img) -> dict:
    if chave:
        tipo, grupo, inst = struct.unpack("<IIQ", chave)
        return {"tipo": tipo, "grupo": grupo, "instancia": inst}
    # sem chave: imagem em retrato (mais alta que larga) é busto; quadrada é rosto
    return {"tipo": TIPO_BUSTO if img.size[1] > img.size[0] else TIPO_ROSTO, "grupo": -1, "instancia": 0}


def retratos_da_memoria(ids: dict[int, str], mem: Memoria | None = None,
                        diagnostico: dict | None = None) -> dict[str, object]:
    """{nome: imagem RGBA} dos Sims (número -> nome) achados na memória do jogo."""
    fechar = mem is None
    mem = mem or abrir_jogo()
    try:
        achado = varrer(mem, set(ids))
        ligados = ligar(mem, achado, set(ids))
        saida = {}
        for sim_id, nome in ids.items():
            imagens = []
            lista = ligados.get(sim_id, [])
            # Confia primeiro na ligação mais forte que achou alguma coisa: A, depois B, depois C.
            for jeito in "ABC":
                if any(j == jeito for _, j, _ in lista):
                    lista = [x for x in lista if x[1] == jeito]
                    break
            for chave, _, inicio in lista:
                b = ler_jpeg(mem, inicio)
                if not b:
                    continue
                try:
                    img = abrir_imagem(b)
                except Exception:
                    continue
                imagens.append((_entrada(chave, img), img))
            img = melhor_entre(imagens)
            if img is not None:
                saida[nome] = img
            if diagnostico is not None:
                diagnostico[nome] = (f"{len(imagens)} imagens na memória do jogo" if imagens
                                     else "não achei na memória do jogo")
        return saida
    finally:
        if fechar:
            mem.fechar()


# ---------- diagnóstico ----------

def main() -> None:
    from retratos import SAIDA, achar_pasta_sims, sims_da_casa
    pasta = achar_pasta_sims()
    if pasta is None:
        raise SystemExit("Não achei a pasta do The Sims 4 (preencha SIMS_MODS no .env).")
    ids = sims_da_casa(pasta)
    destino = SAIDA / "memoria"
    destino.mkdir(parents=True, exist_ok=True)
    rel = []
    diga = lambda *a: (print(*a), rel.append(" ".join(str(x) for x in a)))
    diga("Sims da casa:", {hex(i): n for i, n in ids.items()})
    t0 = time.time()
    mem = abrir_jogo()
    try:
        achado = varrer(mem, set(ids))
        diga(f"Li {achado['lidos'] / 1e9:.1f} GB em {time.time() - t0:.0f} s.")
        diga(f"JPEGs com ALFA na memória: {len(achado['jpegs'])}")
        diga(f"Registros (número do Sim + chave): {len(achado['registros'])}")
        por_sim = defaultdict(set)
        for sim_id, chave, end in achado["registros"]:
            por_sim[sim_id].add(chave)
        for sim_id, nome in ids.items():
            diga(f"  {nome}: {len(por_sim.get(sim_id, ()))} chaves no índice")
        ligados = ligar(mem, achado, set(ids))
        jeitos = defaultdict(int)
        for lst in ligados.values():
            for _, j, _ in lst:
                jeitos[j] += 1
        diga("Ligações chave/Sim -> JPEG por jeito:", dict(jeitos) or "nenhuma")
        for sim_id, nome in ids.items():
            lst = ligados.get(sim_id, [])
            diga(f"  {nome}: {len(lst)} imagens ({', '.join(sorted({j for _, j, _ in lst})) or '-'})")
            for k, (chave, jeito, inicio) in enumerate(lst[:20]):
                b = ler_jpeg(mem, inicio)
                if b:
                    try:
                        abrir_imagem(b).save(destino / f"{nome}_{jeito}_{k:02d}_{inicio:x}.png")
                    except Exception as e:
                        diga(f"    {inicio:x}: não abriu ({e})")
        # Amostra: os bustos maiores encontrados (para ver a olho se os novos estão lá)
        amostra = destino / "amostra"
        amostra.mkdir(exist_ok=True)
        salvos = 0
        for inicio in achado["jpegs"]:
            if salvos >= 60:
                break
            b = ler_jpeg(mem, inicio)
            if not b:
                continue
            try:
                img = abrir_imagem(b)
            except Exception:
                continue
            if img.size[0] >= 128:
                img.save(amostra / f"{inicio:x}_{img.size[0]}x{img.size[1]}.png")
                salvos += 1
        # Em volta dos registros dos Sims, para estudar a estrutura se nada ligou
        with open(destino / "em_volta.txt", "w", encoding="utf-8") as f:
            for sim_id, chave, end in achado["registros"][:40]:
                janela = mem.ler(end - 64, 192) or b""
                f.write(f"{ids.get(sim_id)} {end:x} chave {chave.hex()}\n")
                for k in range(0, len(janela), 16):
                    f.write(f"  {end - 64 + k:x}  {janela[k:k + 16].hex(' ')}\n")
                for outro in achado["chaves"].get(chave, [])[:6]:
                    jan = mem.ler(outro - 48, 128) or b""
                    f.write(f"   chave também em {outro:x}:\n")
                    for k in range(0, len(jan), 16):
                        f.write(f"     {outro - 48 + k:x}  {jan[k:k + 16].hex(' ')}\n")
                f.write("\n")
    finally:
        mem.fechar()
    (destino / "relatorio.txt").write_text("\n".join(rel), encoding="utf-8")
    print(f"\nTudo em {destino}. Mande essa pasta zipada se os Sims novos não aparecerem.")


if __name__ == "__main__":
    main()
