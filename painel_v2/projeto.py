"""Camadas B e C: vestimenta do projeto (60/20/10/10) e boletim do momento (validade 7 dias); memória por projeto."""
from __future__ import annotations

import json
import random
import re
from datetime import date, datetime, timedelta
from pathlib import Path

import yaml

RAIZ = Path(__file__).resolve().parent.parent
SEG_ORDEM = ["alvo", "vizinho", "fora", "cetico"]
NUM = {"baixo": 0, "médio": 1, "alto": 2}


def yml(p: Path) -> dict:
    return yaml.safe_load(p.read_text(encoding="utf-8"))


def cfg() -> dict:
    return yml(RAIZ / "config" / "v2.yaml")


def pasta(projeto: str) -> Path:
    return RAIZ / "projetos" / projeto


def carregar_projeto(projeto: str) -> dict:
    f = pasta(projeto) / "projeto.yaml"
    if not f.is_file():
        raise SystemExit(f"projeto '{projeto}' não existe: crie {f} (veja AGENTS.md)")
    p = yml(f)
    fonte = p.get("publico_fonte")
    if fonte and "segmentos" not in p:
        p["segmentos"] = yml(RAIZ / fonte)["segmentos"]
    p.setdefault("proporcao", cfg()["proporcao_padrao"])
    return p


def _repartir(n: int, props: list[int]) -> list[int]:
    tot = sum(props)
    base = [n * p // tot for p in props]
    for i in sorted(range(len(props)), key=lambda i: n * props[i] % tot, reverse=True)[: n - sum(base)]:
        base[i] += 1
    return base


def _ids_segmentos(proj: dict) -> list[dict]:
    segs = {s["id"]: s for s in proj["segmentos"]}
    ordem = [s for s in SEG_ORDEM if s in segs] + [s for s in segs if s not in SEG_ORDEM]
    return [segs[i] for i in ordem]


def _afinidade(nuc: dict, seg: dict) -> float:
    a, b = seg.get("idades", [18, 75])
    pont = 2.0 if a <= nuc["idade"] <= b else -abs(nuc["idade"] - (a if nuc["idade"] < a else b)) / 10
    if seg["id"] == "cetico":
        pont += {"desconfiado": 2, "analítico": 2}.get(nuc["estilo_decisao"], 0) + (nuc["big_five"]["amabilidade"] == "baixo")
    elif seg["id"] == "alvo":
        pont += {"social": 1, "emocional": 1, "tradicional": 1}.get(nuc["estilo_decisao"], 0)
    return pont


def _objecao(nuc: dict, seg: dict, coer: dict, rng: random.Random) -> str:
    opcoes = seg["objecoes"]
    chaves = coer["estilo_objecao"].get(nuc["estilo_decisao"], [])
    if coer.get("renda_baixa_prefere_preco") and nuc["renda"].startswith(("até 1", "de 1 a 2")):
        chaves = chaves + coer["estilo_objecao"]["econômico"]
    casam = [o for o in opcoes if any(k in o.lower() for k in chaves)]
    return rng.choice(casam or opcoes)


def vestir(projeto: str, nucleos: list[dict], semente: int = 42) -> Path:
    proj = carregar_projeto(projeto)
    coer = yml(RAIZ / "config" / "coerencia.yaml")
    rng = random.Random(f"vestir|{projeto}|{semente}")
    segs = _ids_segmentos(proj)
    props = proj["proporcao"][: len(segs)]
    cont = _repartir(len(nucleos), props)
    livres = list(nucleos)
    atribuicao = {}
    for seg, c in sorted(zip(segs, cont), key=lambda x: {"cetico": 0, "fora": 1, "vizinho": 2}.get(x[0]["id"], 3)):
        livres.sort(key=lambda n: (-_afinidade(n, seg), rng.random()))
        for n in livres[:c]:
            atribuicao[n["id"]] = seg
        livres = livres[c:]
    saida = []
    for n in nucleos:
        seg = atribuicao[n["id"]]
        saida.append({"id": n["id"], "nome": n["nome"], "segmento": seg["id"], "rotulo_segmento": seg["rotulo"], "postura": seg["postura"],
                      "ocupacao": rng.choice(seg["ocupacoes"]), "contexto": rng.choice(seg["contextos"]), "consciencia": rng.choice(seg["consciencia"]),
                      "objecao_tipica": _objecao(n, seg, coer, rng), "celular_projeto": rng.choice(seg["celular"])})
    f = pasta(projeto) / "vestimenta.yaml"
    f.write_text("# Gerado por `painel2.py --vestir` (semente %s). A pessoa-núcleo é a mesma em qualquer projeto; aqui só muda a roupa.\n" % semente
                 + yaml.safe_dump({"projeto": projeto, "semente": semente, "proporcao": props, "personas": saida}, allow_unicode=True, sort_keys=False, width=140), encoding="utf-8")
    return f


def carregar_vestimenta(projeto: str) -> list[dict]:
    f = pasta(projeto) / "vestimenta.yaml"
    if not f.is_file():
        raise SystemExit(f"sem vestimenta: rode `python painel2.py --vestir {projeto}`")
    return yml(f)["personas"]


def _distancia_centro(n: dict) -> float:
    return sum(abs(NUM[v] - 1) for v in n["big_five"].values())


def montar_personas(projeto: str, nucleos: list[dict], n: int, semente: int) -> list[dict]:
    """Subconjunto de n personas mantendo a proporção do projeto; devolve dicts compatíveis com painel.avaliar_persona."""
    proj = carregar_projeto(projeto)
    vest = carregar_vestimenta(projeto)
    por_id = {x["id"]: x for x in nucleos}
    rng = random.Random(f"subconjunto|{projeto}|{semente}|{n}")
    segs = _ids_segmentos(proj)
    cont = _repartir(n, proj["proporcao"][: len(segs)])
    escolhidas = []
    for seg, c in zip(segs, cont):
        grupo = [v for v in vest if v["segmento"] == seg["id"]]
        rng.shuffle(grupo)
        escolhidas += grupo[:c]
    rng.shuffle(escolhidas)
    out = []
    for i, v in enumerate(escolhidas, 1):
        nuc = por_id[v["id"]]
        out.append({**v, "id": v["id"], "idade": nuc["idade"], "celular": f"{nuc['intimidade_celular']} ({v['celular_projeto']})", "nucleo": nuc,
                    "ordem": i, "centralidade": _distancia_centro(nuc)})
    return out


def escolher_claude(personas: list[dict], c: dict, n: int) -> set[str]:
    """~10% no Claude: as `centrais_alvo` personas-alvo mais centrais (Big Five mais perto do 'médio' em tudo, estilo equilibrado) + `ceticos` céticos mais centrais.
    Proporcional quando n < 100."""
    k_alvo = max(1, round(c["centrais_alvo"] * n / 100)) if n < 100 else c["centrais_alvo"]
    k_cet = max(1, round(c["ceticos"] * n / 100)) if n < 100 else c["ceticos"]
    alvo = sorted([p for p in personas if p["segmento"] == "alvo"], key=lambda p: (p["centralidade"], p["id"]))[:k_alvo]
    cet = sorted([p for p in personas if p["segmento"] == "cetico"], key=lambda p: (p["centralidade"], p["id"]))[:k_cet]
    return {p["id"] for p in alvo + cet}


# ------------------------------------------------------------------ boletim do momento
def ultimo_boletim(projeto: str) -> tuple[Path | None, date | None]:
    arqs = sorted(pasta(projeto).glob("momento-*.md"))
    for a in reversed(arqs):
        m = re.search(r"momento-(\d{4}-\d{2}-\d{2})", a.name)
        if m:
            return a, date.fromisoformat(m.group(1))
    return None, None


def estado_boletim(projeto: str, hoje: date | None = None) -> dict:
    hoje = hoje or date.today()
    validade = cfg()["boletim_validade_dias"]
    arq, d = ultimo_boletim(projeto)
    if not arq:
        return {"ok": False, "arquivo": None, "idade_dias": None, "aviso": f"🔴 SEM BOLETIM DO MOMENTO para '{projeto}': rode `python painel2.py --boletim {projeto}` e preencha."}
    idade = (hoje - d).days
    txt = arq.read_text(encoding="utf-8")
    pend = txt.count("[PREENCHER]")
    aviso = ""
    if idade > validade:
        aviso = f"🔴 BOLETIM VENCIDO: {arq.name} tem {idade} dias (validade {validade}). Atualize antes de confiar nesta rodada."
    elif pend:
        aviso = f"🟡 Boletim {arq.name} tem {pend} campo(s) [PREENCHER] vazios: a persona não sabe esses fatos."
    return {"ok": idade <= validade, "arquivo": str(arq), "idade_dias": idade, "aviso": aviso, "texto": txt, "pendentes": pend}


def criar_boletim(projeto: str, hoje: date | None = None) -> Path:
    hoje = hoje or date.today()
    novo = pasta(projeto) / f"momento-{hoje:%Y-%m-%d}.md"
    if novo.exists():
        return novo
    arq, _ = ultimo_boletim(projeto)
    base = arq.read_text(encoding="utf-8") if arq else ""
    if base:
        base = re.sub(r"(?m)^data:.*$", f"data: {hoje:%Y-%m-%d}", base, count=1)
        base = re.sub(r"(?m)^vence:.*$", f"vence: {hoje + timedelta(days=cfg()['boletim_validade_dias']):%Y-%m-%d}", base, count=1)
    else:
        base = (f"---\ndata: {hoje:%Y-%m-%d}\nvence: {hoje + timedelta(days=cfg()['boletim_validade_dias']):%Y-%m-%d}\n---\n# Boletim do momento ({projeto})\n"
                "Só entra aqui fato com DATA e FONTE. A persona sabe só isto + o material.\n\n"
                "## Notícias e tendências da área\n- [PREENCHER] (data, fonte)\n\n## Preços e ofertas de referência\n- [PREENCHER] (data, fonte)\n\n"
                "## Datas e sazonalidade\n- [PREENCHER]\n\n## Nossas métricas reais\n- (lidas de resultados/registro.csv quando houver)\n")
    novo.write_text(base, encoding="utf-8")
    return novo


def metricas_do_registro(projeto: str) -> str:
    import csv
    f = RAIZ / "resultados" / "registro.csv"
    if not f.is_file():
        return ""
    area = carregar_projeto(projeto).get("area", "")
    rows = [r for r in csv.DictReader(open(f, encoding="utf-8")) if r.get("area") == area and r.get("metrica_real")]
    return "\n".join(f"- {r['data']}: {r['peca']} nota do painel {r['nota_painel']}, métrica real {r['metrica_real']} (medida em {r['data_metrica']})" for r in rows[-8:])


# ------------------------------------------------------------------ memória por projeto
def memoria_ler(projeto: str, pid: str) -> str:
    f = pasta(projeto) / "memoria" / f"{pid}.json"
    if not f.is_file():
        return ""
    h = json.loads(f.read_text(encoding="utf-8"))
    if not h:
        return ""
    u = h[-1]
    return f"Você já viu uma versão anterior ({u['peca']}, {u['data']}) e reagiu assim: nota média {u.get('nota')}; objeção: {u.get('objecao', '')[:160]}."


def memoria_gravar(projeto: str, pid: str, peca: str, nota, objecao: str) -> None:
    d = pasta(projeto) / "memoria"
    d.mkdir(parents=True, exist_ok=True)
    f = d / f"{pid}.json"
    h = json.loads(f.read_text(encoding="utf-8")) if f.is_file() else []
    h.append({"data": f"{datetime.now():%Y-%m-%d}", "peca": peca, "nota": nota, "objecao": objecao})
    f.write_text(json.dumps(h[-20:], ensure_ascii=False, indent=1), encoding="utf-8")
