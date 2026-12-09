"""Camada A: 100 núcleos de personalidade distintos e fixos (biblioteca/nucleos/P001..P100.yaml). Sem IA, determinístico por semente."""
from __future__ import annotations

import itertools
import math
import random
import re
import sys
from collections import Counter
from pathlib import Path

import yaml

RAIZ = Path(__file__).resolve().parent.parent
PASTA = RAIZ / "biblioteca" / "nucleos"

NOMES_F = ["Ana", "Marlene", "Luciana", "Fátima", "Sandra", "Cláudia", "Rita", "Vera", "Teresa", "Elaine", "Neusa", "Denise", "Lúcia", "Márcia", "Regina",
           "Simone", "Aparecida", "Cristina", "Helena", "Patrícia", "Joana", "Camila", "Beatriz", "Larissa", "Juliana", "Rosana", "Sueli", "Iracema",
           "Maria", "Tereza", "Gabriela", "Débora", "Raquel", "Solange", "Edna", "Valéria", "Priscila", "Karina", "Nair", "Alessandra", "Bianca",
           "Eliane", "Graça", "Jussara", "Mirian", "Núbia", "Odete", "Quitéria", "Silvia", "Tânia"]
NOMES_M = ["Carlos", "José", "Roberto", "Paulo", "Antônio", "Marcos", "Edson", "Sérgio", "Rogério", "Wagner", "Fábio", "Joaquim", "Adriano", "Gilberto",
           "Cláudio", "Domingos", "Rafael", "Valdir", "Moisés", "Otávio", "João", "Pedro", "Lucas", "Mateus", "Diego", "Rodrigo", "Anderson", "Jorge",
           "Francisco", "Raimundo", "Geraldo", "Altair", "Cleber", "Everton", "Flávio", "Gustavo", "Hélio", "Ivan", "Jair", "Leandro", "Mauro", "Nelson",
           "Osvaldo", "Reginaldo", "Sebastião", "Thiago", "Ulisses", "Vinícius", "Wilson", "Zeca"]
SOBRENOMES = ["Silva", "Souza", "Oliveira", "Santos", "Pereira", "Lima", "Ferreira", "Costa", "Rodrigues", "Almeida", "Nascimento", "Araújo", "Ribeiro",
              "Barbosa", "Carvalho", "Gomes", "Martins", "Rocha", "Dias", "Moreira", "Cardoso", "Teixeira", "Mendes", "Freitas", "Nunes", "Pinto", "Machado",
              "Campos", "Moura", "Batista", "Vieira", "Fernandes", "Correia", "Lopes", "Monteiro", "Azevedo", "Cavalcante", "Andrade", "Farias", "Duarte"]

IDADES = [((18, 24), 14), ((25, 34), 22), ((35, 44), 20), ((45, 54), 18), ((55, 64), 15), ((65, 75), 11)]
REGIOES = [("Sudeste", 42), ("Nordeste", 27), ("Sul", 14), ("Centro-Oeste", 9), ("Norte", 8)]
LOCAIS = {
    "Sudeste": ["capital de São Paulo", "interior de São Paulo", "Rio de Janeiro (capital)", "Belo Horizonte", "interior de Minas Gerais", "Espírito Santo", "periferia da Grande SP"],
    "Nordeste": ["Salvador", "Recife", "Fortaleza", "interior da Bahia", "interior de Pernambuco", "interior do Ceará", "São Luís", "Natal", "Maceió"],
    "Sul": ["Porto Alegre", "Curitiba", "interior do Paraná", "interior do Rio Grande do Sul", "Santa Catarina (litoral)", "interior de Santa Catarina"],
    "Centro-Oeste": ["Brasília (Plano Piloto)", "cidade satélite do DF", "Goiânia", "interior de Goiás", "Campo Grande", "Cuiabá"],
    "Norte": ["Belém", "Manaus", "interior do Pará", "Porto Velho", "Palmas", "Rio Branco"],
}
RENDAS = [("até 1 salário mínimo", 20), ("de 1 a 2 salários mínimos", 28), ("de 2 a 5 salários mínimos", 30), ("de 5 a 10 salários mínimos", 14), ("mais de 10 salários mínimos", 8)]
ESCOLAS = [("fundamental incompleto", 12), ("fundamental completo", 8), ("médio incompleto", 8), ("médio completo", 32), ("superior incompleto", 14),
           ("superior completo", 20), ("pós-graduação", 6)]
GENEROS = [("mulher", 51), ("homem", 49)]

NIVEIS = ["baixo", "médio", "alto"]
TRACOS = ["abertura", "conscienciosidade", "extroversão", "amabilidade", "neuroticismo"]
TRACO_TXT = {
    "abertura": {"baixo": "prefere o conhecido e desconfia de novidade", "médio": "aceita novidade se for explicada", "alto": "curioso(a), gosta de experimentar"},
    "conscienciosidade": {"baixo": "improvisa e deixa para depois", "médio": "se organiza quando precisa", "alto": "planejado(a) e cumpridor(a)"},
    "extroversão": {"baixo": "reservado(a) e fala pouco", "médio": "sociável com quem conhece", "alto": "comunicativo(a) e cheio(a) de contatos"},
    "amabilidade": {"baixo": "direto(a) e crítico(a), não poupa palavra", "médio": "educado(a) mas firme", "alto": "gentil e evita conflito"},
    "neuroticismo": {"baixo": "calmo(a) e tranquilo(a) com risco", "médio": "se preocupa na medida", "alto": "ansioso(a) e pensa no pior"},
}
ESTILOS = {
    "impulsivo": "decide rápido pelo primeiro impacto, sem ler tudo",
    "analítico": "compara, procura prova e lê até o fim antes de decidir",
    "social": "decide olhando o que família e amigos fariam",
    "desconfiado": "assume que pode ser golpe até provarem o contrário",
    "econômico": "olha o preço primeiro e só compra com desconto ou parcelado",
    "emocional": "decide pelo que sente, pela história e pelo tom",
    "tradicional": "prefere o que já conhece e resiste a mudar de hábito",
    "imediatista": "quer resultado agora e perde a paciência com enrolação",
}
DINHEIRO = ["conta cada centavo e anota os gastos", "gasta e depois se arrepende", "só compra parcelado ou com desconto", "paga mais por qualidade e garantia",
            "evita comprar pela internet por medo de golpe", "compra por impulso quando vê promoção"]
CELULAR = ["usa o dia todo e rola sem parar", "usa só para WhatsApp e ligações", "usa com pressa, tela rachada e pacote de dados curto",
           "usa bem, compara preços e instala aplicativos", "usa pouco e prefere ligar"]
FALAR = {
    "popular": ["Ó, isso aí eu não entendi direito não.", "Fala sério, quanto é que custa isso?", "Eita, tá meio complicado pra mim.", "Não tenho tempo pra ficar lendo isso tudo.",
                "Se for bom eu mando pro grupo da família.", "Isso aí é coisa de gente que quer vender."],
    "coloquial": ["Ficou meio confuso, pra ser sincero(a).", "Gostei, mas queria saber o preço logo.", "Tá, mas qual é a pegadinha?", "Isso me lembra uma coisa que já vi por aí.",
                  "Se for rápido, eu até testo.", "Não sou de comprar assim de primeira."],
    "jovem": ["Mano, caiu no tédio nos primeiros segundos.", "Sinceramente, achei cringe.", "Tipo, qual é a ideia disso?", "Se não prender em 2 segundos eu passo.",
              "Pra mim tá meio fake.", "Até que é daora, mas falta um negócio."],
    "formal": ["Achei o material pouco objetivo.", "Seria útil ter a fonte dessa informação.", "A proposta é razoável, mas faltam critérios claros.",
               "Prefiro entender o que estou contratando antes de decidir.", "O tom me pareceu apelativo.", "Há exagero na promessa."],
    "nordestino": ["Oxe, isso aí tá me parecendo conversa pra boi dormir.", "Visse, eu só acredito vendo.", "Vixe, pra que tanta enrolação?", "Se prestar, eu compro, viu?",
                   "Mainha ia gostar disso.", "Eita, o preço é que eu quero saber."],
    "sulista": ["Bah, isso aí tem que ter prova, tchê.", "Barbaridade, é muita informação.", "Tri legal, mas e o preço?", "Capaz que eu compro sem conhecer.",
                "Prefiro ver direito antes de decidir.", "Se for coisa séria eu levo em consideração."],
    "mineiro": ["Uai, mas é isso mesmo?", "Trem bão, mas deixa eu pensar.", "Sô, tem que ver com calma esse negócio.", "Não vou me apressar não, uai.",
                "Tô vendo ainda se compensa.", "Esse trem me parece meio enrolado."],
}
VIESES = ["viés de confirmação: acredita no que já pensava", "aversão a perda: teme perder dinheiro mais do que ganhar", "efeito manada: confia no que muita gente aprova",
          "autoridade: cede a quem parece especialista", "ancoragem: julga tudo pelo primeiro preço que viu", "otimismo: acha que com ele(a) vai dar certo",
          "status quo: prefere não mudar nada", "prova social: precisa ver depoimentos", "viés de escassez: reage a 'últimas vagas'", "ceticismo geral com propaganda",
          "viés de gênero e idade: acha que 'isso não é pra mim'", "pensa curto prazo: o hoje pesa mais que o amanhã", "pessimismo: espera o pior de tudo que é online",
          "viés de familiaridade: prefere o que lembra algo conhecido"]
IRRITA = ["promessa exagerada", "texto longo demais", "voz robótica", "pressa artificial ('só hoje')", "falta de preço", "linguagem difícil", "propaganda enganosa",
          "propaganda barulhenta", "obrigação de cadastro", "falar bonito sem dizer nada", "imagem de baixa qualidade", "ter que baixar outro aplicativo",
          "ser tratado(a) como bobo(a)", "demora para chegar ao ponto"]
CONVENCE = ["depoimento de gente parecida", "número concreto e verificável", "garantia clara", "história com começo, meio e fim", "preço claro desde o início",
            "demonstração rápida", "indicação de alguém de confiança", "explicação simples em poucas linhas", "fonte citada", "tom calmo e honesto",
            "ver o resultado antes de pagar", "algo que economize tempo", "linguagem do dia a dia", "autoridade reconhecida no assunto"]

REGISTRO_PESOS = {"popular": 1, "coloquial": 1, "jovem": 1, "formal": 1, "nordestino": 0, "sulista": 0, "mineiro": 0}


def _estratificado(rng: random.Random, cotas: list[tuple], n: int) -> list:
    lista = []
    for item, c in cotas:
        lista += [item] * round(c * n / 100)
    while len(lista) < n:
        lista.append(rng.choice(cotas)[0])
    lista = lista[:n]
    rng.shuffle(lista)
    return lista


def _valido(idade: int, escola: str, renda: str) -> bool:
    if escola == "pós-graduação" and idade < 27:
        return False
    if escola == "superior completo" and idade < 22:
        return False
    if escola == "superior incompleto" and idade < 18:
        return False
    if renda in ("de 5 a 10 salários mínimos", "mais de 10 salários mínimos") and (idade < 24 or escola in ("fundamental incompleto", "fundamental completo")):
        return False
    return True


def _registro(rng: random.Random, idade: int, escola: str, regiao: str) -> str:
    if idade < 26:
        return rng.choice(["jovem", "jovem", "coloquial"])
    if escola in ("superior completo", "pós-graduação"):
        return rng.choice(["formal", "formal", "coloquial"])
    if regiao == "Nordeste" and rng.random() < 0.5:
        return "nordestino"
    if regiao == "Sul" and rng.random() < 0.5:
        return "sulista"
    if regiao == "Sudeste" and rng.random() < 0.2:
        return "mineiro"
    return rng.choice(["popular", "coloquial", "coloquial"])


def _balanceado(vetores: list[tuple]) -> bool:
    n = len(vetores)
    for i in range(5):
        c = Counter(v[i] for v in vetores)
        if any(not (0.2 * n <= c.get(nv, 0) <= 0.45 * n) for nv in NIVEIS):
            return False
    return True


def _resumo(n: dict) -> str:
    big = n["big_five"]
    temp = "; ".join(TRACO_TXT[t][big[t]] for t in ("abertura", "extroversão", "amabilidade", "neuroticismo"))
    return (f"{n['nome']} tem {n['idade']} anos, é {n['genero']} e vive em {n['local']} ({n['regiao']}). Estudou até {n['escolaridade']} e tem renda {n['renda']}. "
            f"Temperamento: {temp}; {TRACO_TXT['conscienciosidade'][big['conscienciosidade']]}. "
            f"Decide assim: {ESTILOS[n['estilo_decisao']]}. Com dinheiro, {n['relacao_dinheiro']}. No celular, {n['intimidade_celular']}. "
            f"Se irrita com {n['o_que_irrita'][0]} e com {n['o_que_irrita'][1]}; se convence com {n['o_que_convence'][0]} e com {n['o_que_convence'][1]}.")


def gerar(quantidade: int = 100, semente: int = 2026) -> list[dict]:
    """Um conjunto de núcleos (sem checar diversidade; quem checa é `gerar_validado`)."""
    rng = random.Random(f"nucleos|{semente}")
    n = quantidade
    idades_b = _estratificado(rng, [(b, c) for b, c in IDADES], n)
    regioes = _estratificado(rng, REGIOES, n)
    rendas = _estratificado(rng, RENDAS, n)
    escolas = _estratificado(rng, ESCOLAS, n)
    generos = _estratificado(rng, GENEROS, n)
    idades = [rng.randint(*b) for b in idades_b]
    for _ in range(5000):                                   # conserta combinações impossíveis trocando escolaridade/renda entre pessoas
        ruins = [i for i in range(n) if not _valido(idades[i], escolas[i], rendas[i])]
        if not ruins:
            break
        i = rng.choice(ruins)
        j = rng.randrange(n)
        escolas[i], escolas[j] = escolas[j], escolas[i]
        if rng.random() < 0.5:
            rendas[i], rendas[j] = rendas[j], rendas[i]
    combos = list(itertools.product(NIVEIS, repeat=5))
    for _ in range(500):
        rng.shuffle(combos)
        vetores = combos[:n]
        if _balanceado(vetores):
            break
    estilos = (list(ESTILOS) * (n // len(ESTILOS) + 1))[:n]      # balanceia ANTES de embaralhar (100 = 4 estilos com 13 e 4 com 12)
    rng.shuffle(estilos)
    usados, nucleos = set(), []
    for i in range(n):
        genero = generos[i]
        while True:
            nome = f"{rng.choice(NOMES_F if genero == 'mulher' else NOMES_M)} {rng.choice(SOBRENOMES)}"
            if nome not in usados:
                usados.add(nome)
                break
        reg = regioes[i]
        registro = _registro(rng, idades[i], escolas[i], reg)
        nuc = {
            "id": f"P{i + 1:03d}", "nome": nome, "idade": idades[i], "genero": genero, "regiao": reg, "local": rng.choice(LOCAIS[reg]),
            "renda": rendas[i], "escolaridade": escolas[i], "big_five": dict(zip(TRACOS, vetores[i])), "estilo_decisao": estilos[i],
            "relacao_dinheiro": rng.choice(DINHEIRO), "intimidade_celular": rng.choice(CELULAR), "registro_fala": registro,
            "jeito_de_falar": rng.sample(FALAR[registro], 3), "vieses": rng.sample(VIESES, rng.choice([2, 3])),
            "o_que_irrita": rng.sample(IRRITA, 2), "o_que_convence": rng.sample(CONVENCE, 2),
        }
        nuc["resumo"] = _resumo(nuc)
        nucleos.append(nuc)
    return nucleos


# ------------------------------------------------------------------ diversidade (cosseno TF-IDF, só biblioteca padrão)
def _tokens(n: dict) -> list[str]:
    texto = " ".join([n["resumo"].split(".", 1)[1] if "." in n["resumo"] else n["resumo"], " ".join(n["jeito_de_falar"]), " ".join(n["vieses"]),
                      n["local"], n["regiao"], n["renda"], n["escolaridade"], n["registro_fala"], n["estilo_decisao"]])
    palavras = re.findall(r"[a-záéíóúâêôãõçà]+", texto.lower())
    return palavras + [a + "_" + b for a, b in zip(palavras, palavras[1:])]


def similaridades(nucleos: list[dict]) -> list[tuple[float, str, str]]:
    docs = [Counter(_tokens(n)) for n in nucleos]
    N = len(docs)
    df = Counter(t for d in docs for t in d)
    vet = []
    for d in docs:
        v = {t: c * math.log(N / df[t]) for t, c in d.items() if df[t] < N}
        norma = math.sqrt(sum(x * x for x in v.values())) or 1.0
        vet.append({t: x / norma for t, x in v.items()})
    out = []
    for i in range(N):
        for j in range(i + 1, N):
            a, b = (vet[i], vet[j]) if len(vet[i]) < len(vet[j]) else (vet[j], vet[i])
            out.append((sum(x * b.get(t, 0.0) for t, x in a.items()), nucleos[i]["id"], nucleos[j]["id"]))
    out.sort(reverse=True)
    return out


def gerar_validado(quantidade: int = 100, semente: int = 2026, limite: float = 0.55, max_tentativas: int = 200) -> tuple[list[dict], list]:
    """Gera e reamostra o núcleo de pares parecidos demais até passar (ou falha com mensagem clara)."""
    nucleos = gerar(quantidade, semente)
    rng = random.Random(f"reamostra|{semente}")
    sims = similaridades(nucleos)
    for tentativa in range(max_tentativas):
        if not sims or sims[0][0] <= limite:
            return nucleos, sims
        _, a, b = sims[0]
        idx = next(i for i, n in enumerate(nucleos) if n["id"] == b)
        antigo = nucleos[idx]
        novo = dict(antigo)
        novo["o_que_irrita"] = rng.sample(IRRITA, 2)
        novo["o_que_convence"] = rng.sample(CONVENCE, 2)
        novo["vieses"] = rng.sample(VIESES, rng.choice([2, 3]))
        novo["jeito_de_falar"] = rng.sample(FALAR[antigo["registro_fala"]], 3)
        novo["relacao_dinheiro"] = rng.choice(DINHEIRO)
        novo["intimidade_celular"] = rng.choice(CELULAR)
        novo["resumo"] = _resumo(novo)
        nucleos[idx] = novo
        sims = similaridades(nucleos)
    raise SystemExit(f"FALHA: depois de {max_tentativas} reamostragens o par mais parecido ainda tem similaridade {sims[0][0]:.2f} > {limite} ({sims[0][1]} x {sims[0][2]}). "
                     "Aumente os conjuntos de atributos em painel_v2/nucleos.py ou o limite em config/v2.yaml.")


def distribuicao(nucleos: list[dict]) -> dict:
    def faixa(i):
        for (a, b), _ in IDADES:
            if a <= i <= b:
                return f"{a}-{b}"
        return "?"
    return {"idade": Counter(faixa(n["idade"]) for n in nucleos), "regiao": Counter(n["regiao"] for n in nucleos), "renda": Counter(n["renda"] for n in nucleos),
            "escolaridade": Counter(n["escolaridade"] for n in nucleos), "estilo": Counter(n["estilo_decisao"] for n in nucleos),
            "genero": Counter(n["genero"] for n in nucleos), "registro": Counter(n["registro_fala"] for n in nucleos)}


def salvar(nucleos: list[dict], sims: list, limite: float) -> Path:
    PASTA.mkdir(parents=True, exist_ok=True)
    for n in nucleos:
        (PASTA / f"{n['id']}.yaml").write_text(yaml.safe_dump(n, allow_unicode=True, sort_keys=False, width=140), encoding="utf-8")
    return relatorio_diversidade(nucleos, sims, limite)


def relatorio_diversidade(nucleos: list[dict], sims: list, limite: float) -> Path:
    d = distribuicao(nucleos)
    L = ["# Diversidade dos núcleos", "", f"- Núcleos: {len(nucleos)} · nomes únicos: {len({n['nome'] for n in nucleos})} · limite de similaridade {limite}",
         f"- Par mais parecido: {sims[0][1]} x {sims[0][2]} = **{sims[0][0]:.2f}** ({'OK' if sims[0][0] <= limite else 'ACIMA DO LIMITE'})" if sims else "- sem pares", ""]
    for k, c in d.items():
        L.append(f"- {k}: " + ", ".join(f"{a} {b}" for a, b in sorted(c.items(), key=lambda x: -x[1])))
    L += ["", "## 10 pares mais parecidos", "| par | similaridade |", "|---|---|"] + [f"| {a} x {b} | {s:.2f} |" for s, a, b in sims[:10]]
    f = RAIZ / "biblioteca" / "diversidade.md"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text("\n".join(L) + "\n", encoding="utf-8")
    return f


def carregar() -> list[dict]:
    arqs = sorted(PASTA.glob("P*.yaml"))
    if not arqs:
        sys.exit("sem núcleos: rode `python painel2.py --gerar-nucleos`")
    return [yaml.safe_load(a.read_text(encoding="utf-8")) for a in arqs]
