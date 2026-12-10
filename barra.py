"""Retratos recortados da barra da família, na tela do jogo.

O jogo desenha o retrato de cada Sim na barra da família (modo ao vivo) assim
que ele chega, mas só grava esse retrato no localthumbcache.package quando é
fechado. Então, enquanto falta o retrato de alguém, o servidor:

1. tira um print só da janela do jogo (quando ele está na frente da tela);
2. acha na barra um Sim que JÁ tem retrato no arquivo (o seu Sim, por
   exemplo), comparando o rosto do arquivo com o print em vários tamanhos;
3. descobre o tamanho e o espaçamento dos quadradinhos da barra;
4. usa a ordem da família, que o mod grava em jogo.json ("barra"), para
   saber qual quadradinho é de quem, e recorta os que faltam.

Cada tentativa salva retratos_diagnostico/barra.png com os quadrados achados.
"""
from __future__ import annotations

import io
import struct
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from retratos import TIPO_ROSTO, abrir_imagem, ler_recurso

ACEITA = 0.85        # semelhança mínima para dizer "achei o rosto conhecido"
CONFERE = 0.50       # semelhança mínima de outro rosto conhecido no lugar previsto
PASSO_PADRAO = 1.10  # espaçamento entre quadradinhos / tamanho do rosto, se não der para medir


# ---------- rostos conhecidos (do arquivo do jogo) ----------

def rosto_do_arquivo(dados: bytes, entradas: list[dict]):
    """O rosto quadrado maior (96 px) de um Sim, em RGBA."""
    rostos = [e for e in entradas if e["tipo"] == TIPO_ROSTO]
    melhor = None
    for e in rostos:
        try:
            img = abrir_imagem(ler_recurso(dados, e))
        except Exception:
            continue
        if melhor is None or img.size[0] > melhor.size[0] or (img.size[0] == melhor.size[0] and e["grupo"] == 1):
            melhor = img
    return melhor


def _miolo(rosto: Image.Image) -> np.ndarray:
    """O meio do rosto (olhos, nariz, boca), sem o fundo: é o que se compara."""
    cinza = Image.new("RGBA", rosto.size, (128, 128, 128, 255))
    cinza.alpha_composite(rosto)
    w, h = cinza.size
    return np.asarray(cinza.convert("L").crop((int(w * .22), int(h * .18), int(w * .78), int(h * .74))),
                      dtype=np.float64)


# ---------- comparação (correlação normalizada, via FFT) ----------

def _ncc(img: np.ndarray, mol: np.ndarray) -> np.ndarray:
    """Mapa de semelhança (-1..1) do molde em cada posição (canto superior esquerdo)."""
    th, tw = mol.shape
    H, W = img.shape
    if th > H or tw > W:
        return np.full((1, 1), -1.0)
    m = mol - mol.mean()
    norma_m = np.sqrt((m ** 2).sum()) or 1.0
    fh, fw = H + th, W + tw
    F = np.fft.rfft2(img, (fh, fw))
    corr = np.fft.irfft2(F * np.conj(np.fft.rfft2(m, (fh, fw))), (fh, fw))[:H - th + 1, :W - tw + 1]
    soma = np.pad(img, ((1, 0), (1, 0))).cumsum(0).cumsum(1)
    soma2 = np.pad(img ** 2, ((1, 0), (1, 0))).cumsum(0).cumsum(1)

    def janela(s):
        return s[th:, tw:] - s[:-th, tw:] - s[th:, :-tw] + s[:-th, :-tw]
    n = th * tw
    var = janela(soma2) - janela(soma) ** 2 / n
    return corr / (np.sqrt(np.maximum(var, 1e-6)) * norma_m)


def achar_candidatos(tela: Image.Image, rosto: Image.Image, minimo: float = ACEITA, tamanhos=None) -> list:
    """Todos os lugares onde o rosto aparece bem parecido, do mais parecido
    para o menos: [(semelhança, x, y, tamanho)]. O mesmo Sim pode aparecer em
    mais de um lugar (a barra da família e o retrato grande do Sim
    selecionado, no canto da tela)."""
    reduz = 2 if tela.width >= 1600 else 1
    img = np.asarray(tela.convert("L").resize((tela.width // reduz, tela.height // reduz)), dtype=np.float64)
    achados = []
    for t in tamanhos or range(28, 200, 4):
        tp = max(8, t // reduz)
        mapa = _ncc(img, _miolo(rosto.resize((tp, tp), Image.LANCZOS)))
        for _ in range(4):  # os 4 melhores picos deste tamanho
            k = int(mapa.argmax())
            y, x = divmod(k, mapa.shape[1])
            nota = float(mapa.flat[k])
            if nota < minimo:
                break
            achados.append((nota, int((x - tp * .22) * reduz), int((y - tp * .18) * reduz), tp * reduz))
            r = max(2, tp // 2)
            mapa[max(0, y - r):y + r + 1, max(0, x - r):x + r + 1] = -1
    achados.sort(reverse=True)
    unicos = []
    for a in achados:  # o mesmo lugar visto em tamanhos parecidos conta uma vez
        if all(abs(a[1] - u[1]) > u[3] * .5 or abs(a[2] - u[2]) > u[3] * .5 for u in unicos):
            unicos.append(a)
    return unicos


def achar_rosto(tela: Image.Image, rosto: Image.Image, tamanhos=None):
    """(semelhança, x, y, tamanho) do rosto na tela, em pixels da tela.
    x, y é o canto do quadrado do rosto inteiro (como no arquivo)."""
    reduz = 2 if tela.width >= 1600 else 1
    pequena = tela.convert("L").resize((tela.width // reduz, tela.height // reduz))
    img = np.asarray(pequena, dtype=np.float64)
    tamanhos = tamanhos or range(28, 200, 4)  # tamanho do rosto na tela (px)
    melhor = (-1.0, 0, 0, 0)
    for t in tamanhos:
        tp = max(8, t // reduz)
        mol = _miolo(rosto.resize((tp, tp), Image.LANCZOS))
        mapa = _ncc(img, mol)
        k = int(mapa.argmax())
        y, x = divmod(k, mapa.shape[1])
        s = float(mapa.flat[k])
        if s > melhor[0]:
            # volta do miolo para o quadrado inteiro do rosto
            melhor = (s, int((x - tp * .22) * reduz), int((y - tp * .18) * reduz), tp * reduz)
    return melhor


def _semelhanca_em(tela: Image.Image, rosto: Image.Image, x: int, y: int, t: int, folga: int) -> float:
    caixa = (max(0, x - folga), max(0, y - folga), min(tela.width, x + t + folga), min(tela.height, y + t + folga))
    if caixa[2] - caixa[0] < t or caixa[3] - caixa[1] < t // 2:
        return -1.0  # o lugar previsto cai fora da tela
    pedaco = np.asarray(tela.convert("L").crop(caixa), dtype=np.float64)
    mol = _miolo(rosto.resize((t, t), Image.LANCZOS))
    mapa = _ncc(pedaco, mol)
    return float(mapa.max())


VIZINHO = 0.30  # semelhança mínima de um quadradinho vizinho (mesma moldura, mesmo fundo)
PRESENCA = 0.30  # nota mínima do "rosto médio" num quadradinho para dizer que tem um Sim ali
MARGEM = 0.04    # quanto a fileira prevista pode ficar abaixo da melhor fileira possível

# A barra da família do jogo NÃO segue a ordem da família: ela põe os Sims do
# mais velho para o mais novo (visto no print de 23/11: idosa, 3 adultos, os 2
# jovens adultos; entre os da mesma idade, a ordem da família).
ORDEM_IDADES = ['idoso', 'adulto', 'jovem adulto', 'adolescente', 'criança', 'criança pequena', 'bebê']


def ordem_por_idade(ordem: list[int], idades: dict[int, str]) -> list[int] | None:
    """A ordem da família rearrumada do mais velho para o mais novo (empates
    na ordem da família). None se falta a idade de alguém."""
    if any(idades.get(i) not in ORDEM_IDADES for i in ordem):
        return None
    return sorted(ordem, key=lambda i: ORDEM_IDADES.index(idades[i]))  # sorted é estável


def rosto_medio(rostos: list[Image.Image], t: int) -> np.ndarray | None:
    """O miolo médio de vários rostos do arquivo, no tamanho t: serve para
    dizer se um quadradinho tem um rosto qualquer (de um Sim que não conhecemos)."""
    moldes = []
    for r in rostos:
        m = _miolo(r.resize((t, t), Image.LANCZOS))
        moldes.append((m - m.mean()) / (m.std() or 1.0))
    return np.mean(moldes, axis=0) if moldes else None


ESCURO = 0.60  # (com a caixa de tarefa aberta, 24/11: 0.38) abaixo disto (brilho na tela / brilho no arquivo), a tela está escurecida


def brilho_relativo(tela: Image.Image, rosto: Image.Image, x: int, y: int, t: int) -> float:
    """Brilho do rosto na tela dividido pelo brilho do mesmo rosto no arquivo,
    só no miolo do rosto (pele, olhos, boca; sem o fundo, que muda)."""
    w, h = rosto.size
    caixa = (int(w * .22), int(h * .18), int(w * .78), int(h * .74))
    ref = np.asarray(rosto.convert("RGBA").crop(caixa), dtype=np.float64)
    visivel = ref[..., 3] > 128
    if visivel.sum() < 20:
        return 1.0
    na_tela = np.asarray(tela.convert("L").crop((x, y, x + t, y + t)).resize((w, h)).crop(caixa), dtype=np.float64)
    no_arquivo = np.asarray(rosto.convert("RGBA").convert("L").crop(caixa), dtype=np.float64)
    return float(na_tela[visivel].mean() / max(1.0, no_arquivo[visivel].mean()))


def ajustar_no_rosto(cinza: np.ndarray, medio: np.ndarray, x: int, y: int, t: int, folga: int) -> tuple[int, int]:
    """(x, y) do quadrado do rosto ajustado para onde o rosto médio encaixa
    melhor, até `folga` px do previsto (na vertical, no máximo 2 px: a barra
    é reta)."""
    y0, x0 = max(0, y - 2), max(0, x - folga)
    pedaco = cinza[y0:min(cinza.shape[0], y + t + 2), x0:x + t + folga]
    mapa = _ncc(pedaco, medio)
    if mapa.size <= 1:
        return x, y
    # o mapa é do miolo (começa em 22% / 18% do quadrado): só vale perto do previsto
    miolo_x, miolo_y = int(t * .22), int(t * .18)
    cx, cy = x + miolo_x - x0, y + miolo_y - y0
    janela = np.full(mapa.shape, -np.inf)
    ys = slice(max(0, cy - 2), max(0, cy + 3))
    xs = slice(max(0, cx - folga), max(0, cx + folga + 1))
    janela[ys, xs] = mapa[ys, xs]
    if not np.isfinite(janela).any():
        return x, y
    dy, dx = divmod(int(janela.argmax()), mapa.shape[1])
    return x0 + dx - miolo_x, y0 + dy - miolo_y


def presenca(cinza: np.ndarray, medio: np.ndarray, x: int, y: int, t: int, folga: int) -> float:
    """Quanto o quadradinho (x, y, t) parece ter um rosto (-1..1)."""
    if x < 0 or x + t > cinza.shape[1]:
        return -1.0
    pedaco = cinza[max(0, y - folga):min(cinza.shape[0], y + t + folga), max(0, x - folga):x + t + folga]
    return float(_ncc(pedaco, medio).max())


def medir_passo(tela: Image.Image, x: int, y: int, t: int) -> tuple[float, float]:
    """(distância entre quadradinhos vizinhos, semelhança do vizinho). Compara
    o quadradinho achado com a faixa ao lado. Um rosto que não tem vizinho
    parecido não está na barra (é o retrato grande do canto, por exemplo)."""
    cinza = np.asarray(tela.convert("L"), dtype=np.float64)
    y0, y1 = max(0, y), min(cinza.shape[0], y + t)
    x0 = max(0, x - 3 * t)
    faixa = cinza[y0:y1, x0:min(cinza.shape[1], x + 4 * t)]
    quadro = cinza[y0:y1, max(0, x):x + t]
    if faixa.shape[1] < 2 * t or quadro.shape[1] < t or quadro.shape[0] < t // 2:
        return PASSO_PADRAO * t, 0.0
    mapa = _ncc(faixa, quadro)[0]
    meio = x - x0
    candidatos = []
    for lado in (1, -1):
        for d in range(int(t * .95), int(t * 1.6)):
            k = meio + lado * d
            if 0 <= k < len(mapa):
                candidatos.append((float(mapa[k]), d))
    if candidatos:
        nota, d = max(candidatos)
        return float(d), nota
    return PASSO_PADRAO * t, 0.0


# ---------- recortar ----------

def recortar_da_barra(tela: Image.Image, ordens, conhecidos: dict[int, Image.Image],
                      faltam: dict[int, str], diagnostico: Path | None = None, nomes: dict | None = None,
                      modelos: list[Image.Image] | None = None) -> tuple[dict[str, Image.Image], str]:
    """{nome: retrato} dos que faltam, e uma frase sobre o que aconteceu.
    ordens: uma ou mais ordens possíveis da barra (números dos Sims), da mais
    provável para a menos; conhecidos: {número: rosto do arquivo}; modelos:
    rostos quaisquer do arquivo, para reconhecer um quadradinho com rosto.
    Só recorta se a ordem escolhida bate com o que está na tela: os rostos
    conhecidos no lugar certo e um rosto em cada quadradinho recortado."""
    if ordens and isinstance(ordens[0], int):
        ordens = [ordens]
    ordens = [list(o) for o in ordens]
    ordem = ordens[0]
    # Onde cada Sim conhecido aparece; vale o lugar que tem vizinhos (a barra).
    lugares = []  # (nota, sim_id, x, y, t, passo): onde um rosto conhecido aparece com vizinhos
    vistos = []
    for sim_id, rosto in conhecidos.items():
        if sim_id not in ordem:
            continue
        for nota, x, y, t in achar_candidatos(tela, rosto)[:6]:
            s2, x2, y2, t2 = achar_rosto(tela.crop((max(0, x - t), max(0, y - t), x + 2 * t, y + 2 * t)), rosto,
                                         range(max(16, t - 6), t + 7, 1))
            if s2 >= nota:
                nota, x, y, t = s2, max(0, x - t) + x2, max(0, y - t) + y2, t2
            passo, viz = medir_passo(tela, x, y, t)
            vistos.append((x, y, t))
            if len(ordem) > 1 and viz < VIZINHO:
                continue  # sem quadradinho parecido ao lado: não é a barra
            lugares.append((nota, sim_id, x, y, t, passo))
    if not lugares:
        _desenhar(tela, vistos, diagnostico, "não achei a barra da família (achei o rosto só fora dela)" if vistos
                  else "não achei a barra da família")
        return {}, "não achei a barra da família na tela (deixe o jogo no modo ao vivo, com a barra aparecendo)"
    # O mesmo rosto pode aparecer em outros painéis (relacionamentos, avisos):
    # testa cada lugar, do mais parecido para o menos, e fica com o primeiro em
    # que a família inteira confere.
    lugares.sort(key=lambda l: -l[0])
    medio_por_t: dict = {}
    cinza = np.asarray(tela.convert("L"), dtype=np.float64)
    primeira_falha = None
    for lugar in lugares[:8]:
        t = lugar[4]
        if t not in medio_por_t:
            medio_por_t[t] = rosto_medio((modelos or []) + list(conhecidos.values()), t)
        resultado = _tentar_lugar(tela, cinza, medio_por_t[t], lugar, ordens, conhecidos, faltam, nomes)
        if resultado[0] == "ok" or resultado[0] == "escuro":
            _, saida, frase, caixas, texto, rotulos = resultado
            _desenhar(tela, caixas, diagnostico, texto, rotulos)
            return saida, frase
        primeira_falha = primeira_falha or resultado
    _, saida, frase, caixas, texto, rotulos = primeira_falha
    _desenhar(tela, caixas, diagnostico, texto, rotulos)
    return saida, frase


def _tentar_lugar(tela, cinza, medio, lugar, ordens, conhecidos, faltam, nomes):
    """Supõe que o rosto conhecido em `lugar` está na barra e confere a família.
    Devolve ("ok" | "escuro" | "falhou", recortes, frase, caixas, texto do diagnóstico, nomes das caixas)."""
    s, ref, x, y, t, passo = lugar
    ordem = ordens[0]
    rotulo = lambda i: nomes.get(i, "?") if nomes else i
    # Uma janela aberta no jogo (emprego, evento, aviso) escurece a tela toda:
    # o rosto conhecido ainda é achado, mas os recortes sairiam escuros.
    luz = brilho_relativo(tela, conhecidos[ref], x, y, t)
    if luz < ESCURO:
        return ("escuro", {}, f"a tela do jogo está escurecida ({luz:.0%} do brilho normal); feche a janela aberta "
                "no jogo (emprego, aviso...) e o recorte é feito sozinho",
                [(x, y, t)], f"tela escurecida ({luz:.2f}): tem uma janela aberta no jogo?", None)
    n = len(ordem)
    folga = max(3, t // 8)

    # Em qual quadradinho há um rosto (de qualquer Sim): j = quantos passos
    # para a direita (+) ou esquerda (-) do rosto conhecido.
    tem_rosto = {j: (presenca(cinza, medio, int(round(x + j * passo)), y, t, folga) if medio is not None else 0.0)
                 for j in range(-(n - 1), n)}

    def nota_fileira(i_ref):  # média do "tem rosto" nos n quadradinhos, com o conhecido na posição i_ref
        return float(np.mean([tem_rosto[k - i_ref] for k in range(n)]))
    melhor_fileira = max(nota_fileira(i) for i in range(n))

    def confere(cx):  # os outros rostos conhecidos estão onde a ordem diz?
        notas = [_semelhanca_em(tela, conhecidos[i], *cx[i], folga=folga)
                 for i in conhecidos if i in cx and i != ref]
        return min(notas) if notas else 1.0

    candidatas = []
    for o in ordens + [list(reversed(o)) for o in ordens]:
        if ref in o and len(o) == n and o not in candidatas:
            candidatas.append(o)
    motivos = []
    escolhida = None
    for o in candidatas:
        i_ref = o.index(ref)
        caixas = {sim_id: (int(round(x + (k - i_ref) * passo)), y, t) for k, sim_id in enumerate(o)}
        nota = confere(caixas)
        fileira = nota_fileira(i_ref)
        vazios = [rotulo(i) for k, i in enumerate(o) if i in faltam and tem_rosto[k - i_ref] < PRESENCA]
        if nota < CONFERE:
            motivos.append(f"rostos conhecidos fora do lugar ({nota:.2f})")
        elif fileira < melhor_fileira - MARGEM:
            motivos.append(f"a fileira prevista ({fileira:.2f}) tem menos rostos que outra ({melhor_fileira:.2f})")
        elif vazios:
            motivos.append(f"sem rosto no lugar de {', '.join(map(str, vazios))}")
        else:
            escolhida = (o, caixas, nota, fileira)
            break
    if escolhida is None:
        o = candidatas[0] if candidatas else ordem
        i_ref = o.index(ref) if ref in o else 0
        caixas = {sim_id: (int(round(x + (k - i_ref) * passo)), y, t) for k, sim_id in enumerate(o)}
        return ("falhou", {}, "a barra na tela não bateu com a família (" + (motivos[0] if motivos else "?")
                + "); nada recortado, veja retratos_diagnostico/barra.png",
                list(caixas.values()), "nada recortado: " + "; ".join(motivos), [rotulo(i) for i in caixas])
    o, caixas, nota, fileira = escolhida
    # O recorte não passa da largura de um quadradinho (senão pega um pedaço
    # do vizinho) e é centrado no rosto achado perto do lugar previsto (a
    # posição prevista acumula o arredondamento do passo a cada Sim).
    lado = max(8, min(t, int(passo) - 1))
    saida = {}
    for sim_id, nome in faltam.items():
        if sim_id not in caixas:
            continue
        cx, cy, ct = caixas[sim_id]
        if medio is not None:
            cx, cy = ajustar_no_rosto(cinza, medio, cx, cy, ct, folga)
        meio_x, meio_y = cx + ct / 2, cy + ct / 2
        x0, y0 = int(round(meio_x - lado / 2)), max(0, int(round(meio_y - lado / 2)))
        if x0 < 0 or x0 + lado > tela.width:
            continue
        caixas[sim_id] = (x0, y0, lado)
        saida[nome] = tela.crop((x0, y0, x0 + lado, y0 + lado)).convert("RGBA").resize((256, 256), Image.LANCZOS)
    texto = (f"rosto conhecido {s:.2f}, tamanho {t}px, passo {passo:.1f}px, ordem {nota:.2f}, "
             f"rostos na fileira {fileira:.2f} (melhor possível {melhor_fileira:.2f})")
    return ("ok", saida, f"recortados da barra: {', '.join(saida) or 'nenhum'}",
            list(caixas.values()), texto, [rotulo(i) for i in caixas])


def _desenhar(tela, caixas, destino: Path | None, texto: str, nomes=None) -> None:
    if destino is None:
        return
    try:
        img = tela.convert("RGB").copy()
        d = ImageDraw.Draw(img)
        for k, (x, y, t) in enumerate(caixas):
            d.rectangle((x, y, x + t, y + t), outline=(255, 0, 255), width=2)
            if nomes and k < len(nomes):
                d.rectangle((x, y + t + 2, x + t, y + t + 14), fill=(0, 0, 0))
                d.text((x + 2, y + t + 2), str(nomes[k])[:10], fill=(255, 255, 0))
        d.rectangle((0, 0, img.width, 22), fill=(0, 0, 0))
        d.text((6, 4), texto, fill=(255, 255, 255))
        destino.parent.mkdir(parents=True, exist_ok=True)
        img.save(destino)
    except Exception:
        pass
