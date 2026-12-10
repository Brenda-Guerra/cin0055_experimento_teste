"""Gera os moradores da casa com a IA: nome, idade, traços, aspiração,
relação com o Sim inicial e história de cada um.

Traços, aspirações e idades vêm de listas fechadas, do jogo-base do The
Sims 4, para o mod conseguir aplicá-los depois. Os nomes em português abaixo
são as nossas etiquetas; o mod traduz cada uma para o traço do jogo.
"""
import difflib
import logging
import random
import re
from pathlib import Path

from pydantic import BaseModel

from cerebro import ConteudoBloqueado, ErroCerebro, LimiteAtingido, configuracao_seguranca
from filtro import bloqueado
from mundo import consertar_unicode, escrever_json, ler_json, normalizar

log = logging.getLogger("gerador")

# Só idades adultas: a casa tem flerte entre os moradores.
IDADES = ["jovem adulto", "adulto", "idoso"]
GENEROS = ["feminino", "masculino"]

TRACOS = [
    # emocionais
    "Ambicioso", "Alegre", "Criativo", "Gênio", "Melancólico", "Brincalhão",
    "Esquentado", "Romântico", "Autoconfiante",
    # sociais
    "Malvado", "Bondoso", "Maldoso", "Ciumento", "Solitário", "Extrovertido",
    "Esnobe", "Ama a Família", "Odeia Crianças", "Excêntrico",
    # estilo de vida
    "Ativo", "Infantil", "Desastrado", "Guloso", "Preguiçoso", "Materialista",
    "Organizado", "Perfeccionista", "Desleixado", "Ama a Natureza",
    # hobbies
    "Amante de Arte", "Rato de Biblioteca", "Gourmet", "Nerd", "Ama Música",
    "Cleptomaníaco", "Vegetariano",
]

# Nomes como o jogo mostra em português (forma masculina; o jogo flexiona
# pelo gênero do Sim, ex.: "Fabulosamente Rica").
ASPIRACOES = [
    "Fisiculturista", "Pintor Extraordinário", "Autor Best-Seller", "Gênio Musical",
    "Inimigo Público", "Rei das Travessuras", "Família Grande e Feliz",
    "Mestre da Mixologia", "Mestre Cuca", "Fabulosamente Rico", "Barão das Mansões",
    "Sim da Renascença", "Gênio da Informática", "Cérebro Nerd", "Alma Gêmea",
    "Romântico em Série", "Botânico Autônomo", "Estrela da Comédia",
    "Amigo do Mundo", "Grande Festeiro",
]

# Sorteados pelo código a cada /gerar, para a IA não cair sempre nas mesmas
# escolhas. A IA decide dentro do que foi sorteado.
# Situações, não lugares: o lugar é o lote que está aberto no jogo (jogo.json).
TEMAS = [
    "família que herdou a casa de uma tia e não chega a um acordo", "banda que divide o aluguel",
    "colegas de trabalho que viraram roommates", "família que acabou de voltar do exterior",
    "ex-colegas de escola que se reencontraram", "artistas dividindo a casa para economizar",
    "time de futebol amador", "família grande que perdeu o negócio da família",
    "vizinhos que viraram roommates depois de um incêndio", "atores de uma companhia de teatro falida",
    "gente que se juntou para pagar uma dívida", "família reunida por causa de um testamento",
    "estudantes de cursos diferentes", "sócios de um negócio que ainda não deu certo",
    "casa onde todo mundo esconde um segredo", "família que vive de aparências",
]
RELACOES = [
    "irmão ou irmã", "primo ou prima", "melhor amigo de infância", "ex-namorado ou ex-namorada",
    "colega de trabalho", "inquilino que paga atrasado", "rival antigo", "mãe ou pai",
    "tio ou tia", "desconhecido que respondeu a um anúncio", "sócio num negócio que deu errado",
    "vizinho que se mudou para lá", "padrinho ou madrinha", "colega de faculdade",
]
# Carreiras do jogo-base (as do seu jogo, segundo os traços CAS_Story_Career_*).
EMPREGOS = [
    "Astronauta", "Atleta", "Negócios", "Criminoso", "Culinária", "Artista do Entretenimento",
    "Pintor", "Agente Secreto", "Influenciador de Estilo", "Guru da Tecnologia", "Escritor",
]
CHANCE_DESEMPREGADO = 0.3
LETRAS = list("ABCDEFGHIJLMNOPRSTVZ")
PESO_IDADES = [0.45, 0.40, 0.15]  # jovem adulto, adulto, idoso
ORDEM_IDADE = {"jovem adulto": 0, "adulto": 1, "idoso": 2}
# Relações que só fazem sentido se o morador for mais velho que o Sim inicial.
SO_MAIS_VELHO = {"mãe ou pai", "tio ou tia", "padrinho ou madrinha"}
MAX_NOMES_RECENTES = 40

INSTRUCOES = """Você cria os moradores de uma casa no The Sims 4 para um
experimento sobre NPCs generativos. Os moradores são fictícios.

Regras:
- O PRIMEIRO da lista é o Sim inicial. Se houver uma descrição dele, respeite
  tudo o que ela diz (inclusive o nome, se vier) e invente o resto.
- Siga o que foi sorteado para cada morador (gênero, idade, letra do nome,
  relação) e escolha traços e aspiração SÓ entre as opções dadas a ele,
  escritos exatamente como estão. Não escolha sempre as primeiras opções.
- nome: só o primeiro nome, uma palavra, sem sobrenome. Varie a origem dos
  nomes (brasileiros, de outros países, antigos, modernos, incomuns).
- tracos: exatamente 3.
- A idade sorteada não muda. Se a relação sorteada não combinar com as
  idades (ex.: pai mais novo que o filho), troque a relação por outra que
  faça sentido.
- relacao: uma frase dizendo quem ele é para os outros moradores, pelo NOME
  (ex.: "Ex-namorado do Iago; mal conhece o Frederico"). Nunca escreva
  "Sim inicial": use o nome. Para o primeiro, diga como ele chegou à casa.
- historia: 1 ou 2 frases com algo do passado que pode gerar conflito na casa:
  um segredo, uma mágoa, uma dívida, um ciúme. As histórias devem se cruzar e
  combinar com o tema da casa e com o emprego sorteado (ou com o desemprego).
- Tudo para todas as idades: nada sexual, sem palavrão.
- lacos: para CADA PAR de moradores (todos com todos), como os dois se dão
  hoje. Isso vira as barras de relacionamento dentro do jogo, então tem que
  combinar com relacao e historia:
  - a, b: os nomes dos dois.
  - tipo: em poucas palavras ("primos", "melhores amigos", "ex-namorados",
    "namorados", "casados", "rivais", "colegas de trabalho", "acabaram de
    se conhecer"...).
  - amizade: de -100 a 100. Melhores amigos 80 a 100; família próxima e
    amigos 40 a 80; conhecidos 5 a 25; desconhecidos 0 a 10; desafetos -20
    a -50; inimigos -60 a -100. Família pode se odiar (primos rivais: -40).
  - romance: de 0 a 100. Casados 80 a 100; namorados 50 a 80; paixão
    escondida 20 a 40; ex-namorados 0 a 20 (mágoa vai na amizade); o resto 0.
    Parentes sempre 0.
"""


class Ficha(BaseModel):
    nome: str
    genero: str
    idade: str
    tracos: list[str]
    aspiracao: str
    relacao: str
    historia: str


class Laco(BaseModel):
    a: str
    b: str
    tipo: str
    amizade: int
    romance: int


class Casa(BaseModel):
    moradores: list[Ficha]
    lacos: list[Laco]  # sem valor padrão: o google-genai recusa "default" no esquema


class ErroGerador(ErroCerebro):
    """A IA devolveu uma casa que não dá para usar."""


def _casar(valor: str, opcoes: list[str]) -> str | None:
    """Acha a opção da lista, aceitando acento faltando, feminino ('Ambiciosa'),
    acento vindo como código ('G#u00eamea') e pequenos erros de digitação."""
    tabela = {normalizar(o): o for o in opcoes}
    n = normalizar(consertar_unicode(valor))
    if n in tabela:
        return tabela[n]
    if n.endswith("a") and n[:-1] + "o" in tabela:
        return tabela[n[:-1] + "o"]
    if n.endswith("ona") and n[:-3] + "ao" in tabela:  # Brincalhona -> Brincalhão
        return tabela[n[:-3] + "ao"]
    parecida = difflib.get_close_matches(n, list(tabela), n=1, cutoff=0.8)
    return tabela[parecida[0]] if parecida else None


def trocar_sim_inicial(texto: str, nome: str) -> str:
    """'Ex-namorado do Sim inicial' -> 'Ex-namorado do Iago'. A IA às vezes
    escreve o papel em vez do nome, e aí ninguém liga um ao outro.
    'Paulo é o Sim inicial que alugou...' -> 'Alugou...' (e não 'Paulo é o Paulo')."""
    texto = texto or ""
    sem_papel = re.sub(rf"(?i)^\s*(?:ele|ela|{re.escape(nome)})?\s*é\s+[oa]\s+sim inicial\s*[,;.]?\s*(?:que\s+|e\s+)?",
                       "", texto)
    if sem_papel != texto:
        return sem_papel[:1].upper() + sem_papel[1:] if sem_papel.strip() else f"Mora na casa."
    return re.sub(r"(?i)\bsim inicial\b", nome, texto)


PARENTES = ("irm", "prim", "pai", "mae", "filh", "tio", "tia", "avo", "neto", "neta", "sobrinh",
            "cunhad", "padrast", "madrast", "entead", "genro", "nora", "sogr", "gemeo", "gemea", "famil")
LACO_PADRAO = {"tipo": "moram na mesma casa", "amizade": 10, "romance": 0}


def validar_lacos(lacos: list[Laco], fichas: list[dict]) -> None:
    """Põe em cada ficha os laços dela com os outros ("lacos": [{com, tipo,
    amizade, romance}]). Par que a IA esqueceu ganha um laço neutro: no jogo,
    todos precisam pelo menos se conhecer."""
    nomes = {normalizar(f["nome"]): f["nome"] for f in fichas}
    pares = {}
    for l in lacos:
        a = nomes.get(normalizar((consertar_unicode(l.a).split() or [""])[0]))
        b = nomes.get(normalizar((consertar_unicode(l.b).split() or [""])[0]))
        if not a or not b or a == b or frozenset((a, b)) in pares:
            continue
        tipo = consertar_unicode(l.tipo).strip()[:60] or LACO_PADRAO["tipo"]
        if bloqueado(tipo):
            continue
        romance = max(0, min(100, int(l.romance)))
        if any(p in normalizar(tipo) for p in PARENTES):
            romance = 0  # parente nunca tem romance
        pares[frozenset((a, b))] = {"tipo": tipo, "amizade": max(-100, min(100, int(l.amizade))),
                                    "romance": romance}
    for f in fichas:
        f["lacos"] = []
        for outro in fichas:
            if outro is f:
                continue
            laco = pares.get(frozenset((f["nome"], outro["nome"])), LACO_PADRAO)
            f["lacos"].append({"com": outro["nome"], **laco})


def validar_casa(casa: Casa, total: int) -> list[dict]:
    fichas, vistos = [], set()
    for i, f in enumerate(casa.moradores[:total]):
        f = f.model_copy(update={
            "nome": consertar_unicode(f.nome), "relacao": consertar_unicode(f.relacao),
            "historia": consertar_unicode(f.historia), "aspiracao": consertar_unicode(f.aspiracao),
            "tracos": [consertar_unicode(t) for t in f.tracos],
        })
        partes = f.nome.strip().split()
        nome = re.sub(r"[^\w]", "", partes[0]) if partes else ""
        if not nome or normalizar(nome) in vistos:
            raise ErroGerador(f"nome inválido ou repetido: {f.nome!r}")

        tracos = []
        for t in f.tracos:
            achado = _casar(t, TRACOS)
            if achado and achado not in tracos:
                tracos.append(achado)
        if not tracos:
            raise ErroGerador(f"{nome}: nenhum traço da lista ({f.tracos})")

        aspiracao = _casar(f.aspiracao, ASPIRACOES)
        if not aspiracao:
            # Não vale perder a casa inteira (e uma chamada) por uma aspiração.
            aspiracao = random.choice(ASPIRACOES)
            log.warning("%s: aspiração %r fora da lista; sorteei %s", nome, f.aspiracao, aspiracao)

        if bloqueado(f"{f.nome} {f.relacao} {f.historia}"):
            raise ErroGerador(f"{nome}: conteúdo barrado pelo filtro")

        genero = _casar(f.genero, GENEROS) or ("feminino" if normalizar(nome).endswith("a") else "masculino")

        vistos.add(normalizar(nome))
        fichas.append({
            "nome": nome,
            "papel": "inicial" if i == 0 else "gerado",
            "genero": genero,
            "idade": _casar(f.idade, IDADES) or "adulto",
            "tracos": tracos[:3],
            "aspiracao": aspiracao,
            "relacao": f.relacao.strip()[:250],
            "historia": f.historia.strip()[:400],
        })
    if len(fichas) < 3:
        raise ErroGerador(f"só vieram {len(fichas)} moradores")
    if fichas:
        inicial = fichas[0]["nome"]
        for f in fichas:
            f["relacao"] = trocar_sim_inicial(f["relacao"], inicial)
            f["historia"] = trocar_sim_inicial(f["historia"], inicial)
    validar_lacos(casa.lacos, fichas)
    return fichas


def sortear(extras: int, tem_descricao: bool, rng: random.Random | None = None,
            idade_inicial: str | None = None) -> dict:
    """Sorteia o tema da casa e, para cada morador, gênero, idade, letra do
    nome, relação e um leque de traços e aspirações."""
    rng = rng or random.Random()
    letras = rng.sample(LETRAS, extras + 1)
    idades = [rng.choices(IDADES, weights=PESO_IDADES)[0] for _ in range(extras + 1)]
    if idade_inicial in IDADES:
        idades[0] = idade_inicial  # o seu Sim tem idade de verdade

    # Relações sorteadas sem repetir e respeitando a idade: ninguém é pai,
    # tio ou padrinho do Sim inicial sendo mais novo que ele. Com descrição,
    # a idade do Sim inicial é desconhecida, e a IA ajusta (ver INSTRUCOES).
    embaralhadas = rng.sample(RELACOES, len(RELACOES))
    relacoes = [None]
    for i in range(1, extras + 1):
        mais_velho = ORDEM_IDADE[idades[i]] > ORDEM_IDADE[idades[0]]
        escolha = next(r for r in embaralhadas
                       if r not in relacoes and (r not in SO_MAIS_VELHO or tem_descricao or mais_velho))
        relacoes.append(escolha)

    vagas = []
    for i in range(extras + 1):
        vagas.append({
            "genero": rng.choice(GENEROS),
            "idade": idades[i],
            "letra": letras[i],
            "relacao": "é o Sim inicial" if i == 0 else relacoes[i],
            "tracos": rng.sample(TRACOS, 7),
            "aspiracoes": rng.sample(ASPIRACOES, 4),
            "emprego": "Desempregado" if rng.random() < CHANCE_DESEMPREGADO else rng.choice(EMPREGOS),
        })
    if tem_descricao:
        # A descrição manda no Sim inicial; o sorteio vira só sugestão.
        vagas[0].update(genero="o da descrição", idade="a da descrição", letra="qualquer uma")
    return {"tema": rng.choice(TEMAS), "vagas": vagas}


def descrever_lote(lote: dict) -> str:
    """'Casa "Recanto Verde" no bairro Willow Creek (residencial, 30x20); características: ...; tem: 3 camas, piscina...'"""
    if not lote:
        return ""
    partes = [f'"{lote["nome"]}"' if lote.get("nome") else "sem nome"]
    if lote.get("bairro"):
        partes.append(f"no bairro {lote['bairro']}")
    detalhes = [x for x in (lote.get("tipo"), lote.get("tamanho")) if x]
    texto = " ".join(partes) + (f" ({', '.join(detalhes)})" if detalhes else "")
    if lote.get("caracteristicas"):
        texto += f"; características do lote: {', '.join(lote['caracteristicas'])}"
    if lote.get("tem"):
        texto += "; tem: " + ", ".join(f"{n} {k}" for k, n in sorted(lote["tem"].items()))
    return texto


def montar_pedido(descricao: str, sorteio: dict, nomes_proibidos: list[str] = (), jogo: dict | None = None) -> str:
    vagas = sorteio["vagas"]
    jogo = jogo or {}
    ativo, lote = jogo.get("sim_ativo"), jogo.get("lote")
    linhas = [
        f"Monte uma casa com {len(vagas)} moradores: o Sim inicial (o primeiro da "
        f"lista) e mais {len(vagas) - 1} que moram com ele.",
        f"Tema da casa: {sorteio['tema']}.",
    ]
    if lote:
        linhas.append(
            f"O LUGAR (é o lote aberto no jogo, não invente outro): {descrever_lote(lote)}. "
            "As histórias, a relação de cada um com a casa e o tema têm que combinar com "
            "este lugar e com o que ele tem (nada de praia ou fazenda se o lote não for assim). "
            "Use o número de camas para ver se cabe todo mundo ou se alguém vai dormir no sofá.")
    if ativo:
        tracos = ", ".join(ativo.get("tracos", [])) or "não informados (escolha 3 da lista)"
        linhas.append(
            f"O Sim inicial JÁ EXISTE no jogo (é o Sim de quem conduz o experimento): "
            f"nome {ativo['nome']}; gênero {ativo.get('genero')}; idade {ativo.get('idade')}; "
            f"traços {tracos}; aspiração {ativo.get('aspiracao') or 'não informada'}; "
            f"emprego {ativo.get('emprego') or 'Desempregado'}. Use exatamente estes dados "
            f"no primeiro morador; invente só a relacao e a historia dele, e os outros "
            f"moradores giram em torno dele.")
        if descricao.strip():
            linhas.append(f"Pedido de quem conduz, para a casa: {descricao.strip()}")
    else:
        inicial = descricao.strip() or "não há descrição: invente o Sim inicial também"
        linhas.append(f"Descrição do Sim inicial: {inicial}")
    linhas += ["", "Sorteio para cada morador, na ordem:"]
    for i, v in enumerate(vagas, 1):
        if i == 1 and ativo:
            linhas.append(f"1. {ativo['nome']} (já existe; use os dados acima)")
            continue
        linhas.append(
            f"{i}. gênero: {v['genero']}; idade: {v['idade']}; nome começa com: {v['letra']}; "
            f"relação com o Sim inicial: {v['relacao']}; emprego: {v['emprego']}; "
            f"traços (escolha 3): {', '.join(v['tracos'])}; "
            f"aspiração (escolha 1): {', '.join(v['aspiracoes'])}"
        )
    if nomes_proibidos:
        linhas += ["", f"Não use estes nomes (já apareceram): {', '.join(nomes_proibidos)}."]
    return "\n".join(linhas)


def usar_sim_ativo(casa: Casa, ativo: dict) -> Casa:
    """Força no primeiro morador os dados reais do seu Sim (a IA às vezes
    troca o nome ou os traços)."""
    if not casa.moradores:
        return casa
    primeiro = casa.moradores[0]
    nome_ia = primeiro.nome
    novo = primeiro.model_copy(update={
        "nome": ativo["nome"], "genero": ativo.get("genero") or primeiro.genero,
        "idade": ativo.get("idade") or primeiro.idade,
        "tracos": ativo.get("tracos") or primeiro.tracos,
        "aspiracao": ativo.get("aspiracao") or primeiro.aspiracao,
    })
    # Se a IA rebatizou o Sim, os laços dela usam o nome errado: conserta.
    lacos = [l.model_copy(update={"a": ativo["nome"] if normalizar(l.a) == normalizar(nome_ia) else l.a,
                                  "b": ativo["nome"] if normalizar(l.b) == normalizar(nome_ia) else l.b})
             for l in casa.lacos]
    return casa.model_copy(update={"moradores": [novo] + casa.moradores[1:], "lacos": lacos})


class Gerador:
    def __init__(self, cerebro, minimo: int = 2, maximo: int = 4, arquivo_recentes=None, ler_jogo=None):
        # Usa o mesmo cliente e o mesmo modelo do Gemini do cérebro.
        self.cerebro = cerebro
        self.ler_jogo = ler_jogo  # função que devolve o jogo.json do mod (ou None)
        self.minimo, self.maximo = minimo, maximo
        self.arquivo_recentes = Path(arquivo_recentes) if arquivo_recentes else None

    def _nomes_recentes(self) -> list[str]:
        return ler_json(self.arquivo_recentes, []) if self.arquivo_recentes else []

    def _guardar_nomes(self, fichas: list[dict]) -> None:
        if self.arquivo_recentes:
            nomes = self._nomes_recentes() + [f["nome"] for f in fichas]
            escrever_json(self.arquivo_recentes, nomes[-MAX_NOMES_RECENTES:])

    async def gerar(self, descricao: str) -> list[dict]:
        jogo = (self.ler_jogo() if self.ler_jogo else None) or {}
        ativo = jogo.get("sim_ativo")
        if not jogo:
            log.warning("Sem jogo.json: o mod não está rodando? A casa sai sem o seu Sim e sem conhecer o lote.")
        extras = random.randint(self.minimo, self.maximo)
        sorteio = sortear(extras, bool(descricao.strip()) and not ativo,
                          idade_inicial=(ativo or {}).get("idade"))
        recentes = [n for n in self._nomes_recentes() if not ativo or normalizar(n) != normalizar(ativo["nome"])]
        pedido = montar_pedido(descricao, sorteio, recentes, jogo)
        log.info("Sorteio: tema=%s", sorteio["tema"])
        try:
            casa = await self.cerebro.perguntar_json(pedido, INSTRUCOES, Casa, 1.2, "a geração")
        except ConteudoBloqueado:
            raise
        except ErroCerebro as e:
            if str(e).startswith("resposta inválida"):
                raise ErroGerador(str(e)) from e
            raise
        if ativo:
            casa = usar_sim_ativo(casa, ativo)
        fichas = validar_casa(casa, extras + 1)
        for ficha, vaga in zip(fichas, sorteio["vagas"]):
            ficha["emprego"] = vaga["emprego"]  # o emprego é do sorteio, não da IA
        if ativo and fichas:
            # O seu Sim não é criado pelo mod: só entra na história e nos laços.
            fichas[0].update(existente=True, sim_id=ativo.get("sim_id"),
                             emprego=ativo.get("emprego") or "Desempregado")
        self._guardar_nomes(fichas[1:] if ativo else fichas)
        return fichas
