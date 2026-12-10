"""Investiga os retratos que o próprio jogo gera (os da barra da família e das
notificações), guardados em localthumbcache.package.

    python retratos.py

O que faz:
1. Copia o localthumbcache.package (o jogo pode estar aberto).
2. Lista os tipos de recurso que há dentro e quantos de cada.
3. Procura recursos cujo número (instância) bate com o número de algum Sim
   da casa atual (lido da pasta de troca do mod) e exporta essas imagens.
4. Exporta uma amostra das maiores imagens de cada tipo, para ver a olho
   onde ficam os retratos.

Tudo vai para a pasta retratos_diagnostico/ (os retratos de cada morador
em retratos_diagnostico/retratos/). O servidor usa as mesmas funções
(mapa_retratos, melhor_retrato, extrair) para pôr os retratos na página.
"""
import io
import json
import os
import shutil
import struct
import sys
import tempfile
import zlib
from collections import Counter, defaultdict
from pathlib import Path

AQUI = Path(__file__).resolve().parent
SAIDA = AQUI / "retratos_diagnostico"


# ---------- o formato DBPF 2.x (pacotes do The Sims 4) ----------

def ler_indice(dados: bytes) -> list[dict]:
    if dados[:4] != b"DBPF":
        raise ValueError("não é um pacote DBPF")
    total = struct.unpack_from("<I", dados, 36)[0]
    pos = struct.unpack_from("<I", dados, 64)[0] or struct.unpack_from("<I", dados, 40)[0]
    flags = struct.unpack_from("<I", dados, pos)[0]
    pos += 4
    fixos = {}
    for bit, campo in ((0, "tipo"), (1, "grupo"), (2, "inst_alta")):
        if flags & (1 << bit):
            fixos[campo] = struct.unpack_from("<I", dados, pos)[0]
            pos += 4
    entradas = []
    for _ in range(total):
        e = {}
        for campo in ("tipo", "grupo", "inst_alta"):
            if campo in fixos:
                e[campo] = fixos[campo]
            else:
                e[campo] = struct.unpack_from("<I", dados, pos)[0]
                pos += 4
        e["inst_baixa"], e["pos"], tam, e["mem"] = struct.unpack_from("<IIII", dados, pos)
        pos += 16
        e["tam"] = tam & 0x7FFFFFFF
        e["comp"] = 0
        if tam & 0x80000000:
            e["comp"], _ = struct.unpack_from("<HH", dados, pos)
            pos += 4
        e["instancia"] = (e["inst_alta"] << 32) | e["inst_baixa"]
        entradas.append(e)
    return entradas


def refpack(src: bytes) -> bytes:
    """Descompressão 'interna' (RefPack/QFS) dos pacotes da EA."""
    flags = src[0]
    pos = 2
    tam_len = 4 if flags & 0x80 else 3
    tamanho = int.from_bytes(src[pos:pos + tam_len], "big")
    pos += tam_len
    out = bytearray()
    while pos < len(src) and len(out) < tamanho:
        b0 = src[pos]
        if b0 < 0x80:
            b1 = src[pos + 1]
            literal = b0 & 3
            copia = ((b0 & 0x1C) >> 2) + 3
            dist = ((b0 & 0x60) << 3) + b1 + 1
            pos += 2
        elif b0 < 0xC0:
            b1, b2 = src[pos + 1], src[pos + 2]
            literal = (b1 & 0xC0) >> 6
            copia = (b0 & 0x3F) + 4
            dist = ((b1 & 0x3F) << 8) + b2 + 1
            pos += 3
        elif b0 < 0xE0:
            b1, b2, b3 = src[pos + 1], src[pos + 2], src[pos + 3]
            literal = b0 & 3
            copia = ((b0 & 0x0C) << 6) + b3 + 5
            dist = ((b0 & 0x10) << 12) + (b1 << 8) + b2 + 1
            pos += 4
        elif b0 < 0xFC:
            literal = ((b0 & 0x1F) << 2) + 4
            copia = 0
            dist = 0
            pos += 1
        else:
            literal = b0 & 3
            copia = 0
            dist = 0
            pos += 1
        out += src[pos:pos + literal]
        pos += literal
        for _ in range(copia):
            out.append(out[-dist])
        if b0 >= 0xFC:
            break
    return bytes(out)


def ler_recurso(dados: bytes, e: dict) -> bytes:
    bruto = dados[e["pos"]:e["pos"] + e["tam"]]
    if e["comp"] == 0x5A42:
        return zlib.decompress(bruto)
    if e["comp"] == 0xFFFF:
        return refpack(bruto)
    return bruto


def tipo_imagem(b: bytes) -> str | None:
    if b[:3] == b"\xff\xd8\xff":
        return "jpg"
    if b[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if b[:4] == b"DDS ":
        return "dds"
    # JPEG com cabeçalho na frente (às vezes há bytes antes do FF D8)
    i = b.find(b"\xff\xd8\xff", 0, 64)
    return "jpg+" if i > 0 else None


def salvar(img: bytes, tipo: str, destino: Path) -> None:
    destino.parent.mkdir(parents=True, exist_ok=True)
    if tipo == "jpg+":
        img = img[img.find(b"\xff\xd8\xff"):]
        tipo = "jpg"
    destino.with_suffix("." + tipo).write_bytes(img)


# ---------- os retratos de cada Sim ----------
#
# Descoberto em 08/11 com o localthumbcache.package do teste: o recurso
# 0xB93A9915 é um índice. Cada registro termina com a chave da imagem
# (tipo, grupo, instância) e, 12 bytes antes dela, vem o número do Sim.
# Os retratos são do tipo 0x16CCF748 (busto, 128/256 px, uma pose por grupo;
# o grupo 0xE2 é a pose mais comum) e 0xE18CAEE2 (rosto quadrado da barra,
# 48/96 px).

TIPO_INDICE = 0xB93A9915
TIPO_BUSTO = 0x16CCF748
TIPO_ROSTO = 0xE18CAEE2
# Poses preferidas (grupos dos bustos): a padrão e as mais neutras primeiro.
POSES = [0xE2, 0x1, 0x82, 0x12, 0x132, 0x1C2, 0x1E2, 0x1F2, 0x22, 0x112, 0x1D2, 0x172, 0x32, 0x62, 0x152]
# A transparência vem num segmento "ALFA" do JPEG: "ALFA" + tamanho (4 bytes,
# big-endian) + um PNG em tons de cinza que é a máscara.


def mapa_retratos(dados: bytes, entradas: list[dict] | None = None) -> dict[int, list[dict]]:
    """{número do Sim: [entradas de imagem dele]}"""
    entradas = entradas if entradas is not None else ler_indice(dados)
    indice = next((e for e in entradas if e["tipo"] == TIPO_INDICE), None)
    if indice is None:
        return {}
    b = ler_recurso(dados, indice)
    mapa: dict[int, list[dict]] = {}
    for e in entradas:
        if e["tipo"] not in (TIPO_BUSTO, TIPO_ROSTO):
            continue
        p = b.find(struct.pack("<IIQ", e["tipo"], e["grupo"], e["instancia"]))
        if p >= 12:
            mapa.setdefault(struct.unpack_from("<Q", b, p - 12)[0], []).append(e)
    return mapa


def abrir_imagem(b: bytes):
    """JPEG do cache -> imagem RGBA, usando a máscara ALFA quando existe."""
    from PIL import Image
    rgb = Image.open(io.BytesIO(b[b.find(b"\xff\xd8"):])).convert("RGB")
    i = b.find(b"ALFA", 0, 200)
    if i < 0:
        return rgb.convert("RGBA")
    n = struct.unpack(">I", b[i + 4:i + 8])[0]
    try:
        alfa = Image.open(io.BytesIO(b[i + 8:i + 8 + n])).convert("L").resize(rgb.size)
    except Exception:
        return rgb.convert("RGBA")
    rgba = rgb.copy()
    rgba.putalpha(alfa)
    return rgba


def _cor_media(img) -> tuple[float, float, float]:
    """Cor média dos pixels visíveis (para achar as cópias com brilho colorido)."""
    pequena = img.resize((32, 32))
    px = [p for p in pequena.getdata() if p[3] > 128] or list(pequena.getdata())
    return tuple(sum(p[c] for p in px) / len(px) for c in range(3))


def melhor_retrato(dados: bytes, lista: list[dict]):
    """O retrato mais bonito do Sim (RGBA): um busto numa pose neutra, sem o
    brilho colorido de destaque; se não houver busto, o rosto quadrado."""
    imagens = []
    for e in lista:
        try:
            imagens.append((e, abrir_imagem(ler_recurso(dados, e))))
        except Exception:
            continue
    return melhor_entre(imagens)


def melhor_entre(imagens: list):
    """Escolhe entre [(entrada {"tipo", "grupo"}, imagem RGBA)]."""
    if not imagens:
        return None
    bustos = [(e, img) for e, img in imagens if e["tipo"] == TIPO_BUSTO]
    if bustos:
        # As cópias com brilho (roxo, vermelho...) fogem da cor típica do Sim.
        cores = [_cor_media(img) for _, img in bustos]
        mediana = tuple(sorted(c[i] for c in cores)[len(cores) // 2] for i in range(3))
        dist = [sum((c[i] - mediana[i]) ** 2 for i in range(3)) ** 0.5 for c in cores]
        normais = [b for b, d in zip(bustos, dist) if d < 45] or bustos
        pose = lambda e: POSES.index(e["grupo"]) if e["grupo"] in POSES else len(POSES)
        return min(normais, key=lambda ei: (-ei[1].size[0], pose(ei[0])))[1]  # maior primeiro, depois a pose
    return max(imagens, key=lambda ei: ei[1].size[0])[1]


def extrair(pacote: Path, ids: dict[int, str], diagnostico: dict | None = None) -> dict[str, object]:
    """{nome: imagem} dos Sims (número -> nome) que têm retrato no cache do jogo.
    Se `diagnostico` for um dict, ele recebe {nome: "no cache" | "fora do cache"}."""
    copia = Path(tempfile.mkdtemp()) / "localthumbcache.package"
    try:
        shutil.copy2(pacote, copia)  # o jogo pode estar com o arquivo aberto
        dados = copia.read_bytes()
    finally:
        shutil.rmtree(copia.parent, ignore_errors=True)
    mapa = mapa_retratos(dados)
    achados = {}
    if diagnostico is not None:
        for sim_id, nome in ids.items():
            diagnostico[nome] = f"{len(mapa[sim_id])} imagens no cache" if sim_id in mapa else "ainda não está no cache"
    for sim_id, nome in ids.items():
        if sim_id in mapa:
            img = melhor_retrato(dados, mapa[sim_id])
            if img is not None:
                achados[nome] = img
    return achados


# ---------- achar os arquivos ----------

def achar_pasta_sims() -> Path | None:
    mods = os.getenv("SIMS_MODS")
    if mods and Path(mods).parent.is_dir():
        return Path(mods).parent
    casa = Path.home()
    for docs in ("Documents", "Documentos", "OneDrive/Documents", "OneDrive/Documentos"):
        p = casa / docs / "Electronic Arts" / "The Sims 4"
        if p.is_dir():
            return p
    return None


def ler_json(p: Path, padrao):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return padrao


def sims_da_casa(pasta_sims: Path) -> dict[int, str]:
    troca = Path(os.getenv("PASTA_TROCA") or (pasta_sims / "Mods" / "npcgen" / "troca"))
    ids = {}
    for f in ler_json(troca / "casa.json", {}).get("sims", []):
        if f.get("sim_id"):
            ids[int(f["sim_id"])] = f["nome"]
    ativo = ler_json(troca / "jogo.json", {}).get("sim_ativo") or {}
    if ativo.get("sim_id"):
        ids[int(ativo["sim_id"])] = ativo.get("nome", "seu Sim")
    for m in ler_json(troca / "jogo.json", {}).get("moradores", []):
        if m.get("sim_id"):
            ids[int(m["sim_id"])] = m["nome"]
    for i in ler_json(troca / "criados.json", {}).get("ids", []):
        ids.setdefault(int(i), f"criado {i}")
    return ids


def main() -> None:
    try:
        from dotenv import load_dotenv
        load_dotenv(AQUI / ".env")
    except ImportError:
        pass
    pasta = Path(sys.argv[1]) if len(sys.argv) > 1 else achar_pasta_sims()
    if pasta is None:
        raise SystemExit("Não achei a pasta do The Sims 4. Rode: python retratos.py \"C:/.../Electronic Arts/The Sims 4\"")
    pacote = pasta / "localthumbcache.package"
    if not pacote.exists():
        raise SystemExit(f"Não achei {pacote}")
    SAIDA.mkdir(exist_ok=True)
    copia = Path(tempfile.mkdtemp()) / "localthumbcache.package"
    shutil.copy2(pacote, copia)
    dados = copia.read_bytes()
    entradas = ler_indice(dados)
    sims = sims_da_casa(pasta)
    linhas = [f"Pacote: {pacote} ({len(dados) // 1024} KB, {len(entradas)} recursos)",
              f"Sims da casa (número -> nome): {sims or 'nenhum achado na pasta de troca'}", ""]

    por_tipo = defaultdict(list)
    for e in entradas:
        por_tipo[e["tipo"]].append(e)
    linhas.append("Tipos de recurso (tipo: quantos, tipo de imagem):")
    formatos = {}
    for tipo, lista in sorted(por_tipo.items(), key=lambda kv: -len(kv[1])):
        try:
            formatos[tipo] = tipo_imagem(ler_recurso(dados, lista[0])[:64])
        except Exception as ex:
            formatos[tipo] = f"erro: {ex}"
        linhas.append(f"  0x{tipo:08X}: {len(lista)}  ({formatos[tipo] or 'não é imagem'})")

    # 1) recursos cujo número bate com algum Sim
    linhas += ["", "Recursos com o número de um Sim da casa:"]
    baixos = {i & 0xFFFFFFFF: i for i in sims}
    achados = 0
    for e in entradas:
        sim = None
        if e["instancia"] in sims:
            sim, como = e["instancia"], "instância inteira"
        elif e["inst_baixa"] in baixos:
            sim, como = baixos[e["inst_baixa"]], "metade baixa da instância"
        elif e["inst_alta"] in baixos:
            sim, como = baixos[e["inst_alta"]], "metade alta da instância"
        elif e["grupo"] in baixos:
            sim, como = baixos[e["grupo"]], "grupo"
        if sim is None:
            continue
        achados += 1
        try:
            img = ler_recurso(dados, e)
            fmt = tipo_imagem(img[:64])
        except Exception as ex:
            img, fmt = b"", f"erro {ex}"
        nome = f"{sims[sim]}_tipo{e['tipo']:08X}_inst{e['instancia']:016X}"
        if fmt in ("jpg", "png", "jpg+", "dds"):
            salvar(img, fmt, SAIDA / "por_sim" / nome)
        linhas.append(f"  {sims[sim]}: tipo 0x{e['tipo']:08X} grupo 0x{e['grupo']:08X} "
                      f"instância 0x{e['instancia']:016X} ({como}), {len(img)} bytes, {fmt}")
    if not achados:
        linhas.append("  nenhum (os retratos podem usar outro número; veja a amostra)")

    # 1b) pelo índice do cache (o jeito que funciona)
    mapa = mapa_retratos(dados, entradas)
    linhas += ["", f"Pelo índice do cache: {len(mapa)} Sims com retrato."]
    for sim_id, nome in sims.items():
        img = melhor_retrato(dados, mapa.get(sim_id, []))
        if img is None:
            linhas.append(f"  {nome} (0x{sim_id:016X}): sem retrato no cache ainda")
            continue
        destino = SAIDA / "retratos" / f"{nome}.png"
        destino.parent.mkdir(parents=True, exist_ok=True)
        img.save(destino, "PNG")
        linhas.append(f"  {nome} (0x{sim_id:016X}): {len(mapa[sim_id])} imagens, salvo {destino.name} {img.size}")

    # 2) amostra: as maiores imagens de cada tipo
    linhas += ["", "Amostra exportada (as 12 maiores de cada tipo de imagem) em retratos_diagnostico/amostra/:"]
    for tipo, lista in por_tipo.items():
        if formatos.get(tipo) not in ("jpg", "png", "jpg+"):
            continue
        for e in sorted(lista, key=lambda x: -x["mem"])[:12]:
            try:
                img = ler_recurso(dados, e)
                fmt = tipo_imagem(img[:64])
                if fmt:
                    salvar(img, fmt, SAIDA / "amostra" / f"tipo{tipo:08X}" /
                           f"inst{e['instancia']:016X}_grupo{e['grupo']:08X}")
            except Exception:
                continue
        linhas.append(f"  tipo{tipo:08X}/")
    relatorio = "\n".join(linhas)
    (SAIDA / "relatorio.txt").write_text(relatorio, encoding="utf-8")
    print(relatorio)
    print(f"\nPronto. Abra a pasta {SAIDA} e veja em qual subpasta estão os rostos dos Sims.")


if __name__ == "__main__":
    main()
