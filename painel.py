#!/usr/bin/env python
"""Painel de Personas v1: filtro ANTES de gastar (anúncio, postagem). Reação SIMULADA, nunca depoimento, nunca previsão de venda.
Uso:
  python painel.py --modo pagina  --publico exemplo-pagina --entrada entradas/exemplo-pagina --n 20
  python painel.py --modo roteiro --publico exemplo-video --entrada entradas/exemplo-video-b --entrada-b entradas/exemplo-video-a --n 20
  python painel.py --gerar-personas --publico exemplo-pagina --n 20      (só gera as personas e mostra o hash)
  python painel.py --verificar-chaves                                    (procura valores de chaves em saidas/logs)
  python painel.py --relatorio-areas                                     (calibração: o painel acertou a ordem?)
Chaves: só do .env (nunca impressas). Provedores em config/provedores.yaml, modos em config/modos/*.yaml."""
from __future__ import annotations

import argparse
import base64
import csv
import hashlib
import json
import os
import random
import re
import statistics
import sys
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

import yaml

RAIZ = Path(__file__).resolve().parent
NOMES = ["Ana", "Carlos", "Marlene", "José", "Luciana", "Roberto", "Fátima", "Paulo", "Sandra", "Antônio", "Cláudia", "Marcos", "Rita", "Edson",
         "Vera", "Sérgio", "Teresa", "Rogério", "Elaine", "Wagner", "Neusa", "Fábio", "Denise", "Joaquim", "Lúcia", "Adriano", "Márcia", "Gilberto",
         "Regina", "Cláudio", "Simone", "Domingos", "Aparecida", "Rafael", "Cristina", "Valdir", "Helena", "Moisés", "Patrícia", "Otávio"]
SOBRENOMES = ["Silva", "Souza", "Oliveira", "Santos", "Pereira", "Lima", "Ferreira", "Costa", "Rodrigues", "Almeida", "Nascimento", "Araújo",
              "Ribeiro", "Barbosa", "Carvalho", "Gomes", "Martins", "Rocha", "Dias", "Moreira"]
_LOCK = threading.Lock()
SEGREDOS: list[str] = []


def scrub(s) -> str:
    s = str(s)
    for v in SEGREDOS:
        s = s.replace(v, "***")
    return s


def log(m):
    print(scrub(f"{datetime.now():%H:%M:%S} {m}"), flush=True)


def carregar_env() -> dict:
    env = {}
    for p in [RAIZ / ".env", RAIZ.parent.parent / ".env"]:        # .env local (ou duas pastas acima)
        if p.is_file():
            for ln in open(p, encoding="utf-8-sig", errors="ignore"):
                ln = ln.strip()
                if "=" in ln and not ln.startswith("#"):
                    k, v = ln.split("=", 1)
                    env.setdefault(k.strip(), v.strip().strip('"').strip("'"))
    for k, v in os.environ.items():
        env.setdefault(k, v)
    SEGREDOS[:] = [v for k, v in env.items() if v and len(v) > 8 and re.search(r"KEY|TOKEN|SECRET", k, re.I)]
    return env


def yml(p: Path) -> dict:
    return yaml.safe_load(p.read_text(encoding="utf-8"))


# ---------------------------------------------------------------- personas
def repartir(n: int, props: list[int]) -> list[int]:
    """Maior resto: 20 -> 12/4/2/2 (60/20/10/10)."""
    tot = sum(props)
    base = [n * p // tot for p in props]
    resto = sorted(range(len(props)), key=lambda i: (n * props[i] % tot), reverse=True)
    for i in resto[: n - sum(base)]:
        base[i] += 1
    return base


def gerar_personas(publico: dict, n: int, semente: int) -> list[dict]:
    rng = random.Random(f"{publico['nome']}|{semente}|{n}")
    segs = publico["segmentos"]
    cont = repartir(n, [s["proporcao"] for s in segs])
    personas, usados = [], set()
    for s, c in zip(segs, cont):
        for _ in range(c):
            while True:
                nome = f"{rng.choice(NOMES)} {rng.choice(SOBRENOMES)}"
                if nome not in usados:
                    usados.add(nome)
                    break
            personas.append({"id": f"P{len(personas) + 1:03d}", "nome": nome, "segmento": s["id"], "rotulo_segmento": s["rotulo"], "postura": s["postura"],
                             "idade": rng.randint(*s["idades"]), "ocupacao": rng.choice(s["ocupacoes"]), "contexto": rng.choice(s["contextos"]),
                             "consciencia": rng.choice(s["consciencia"]), "objecao_tipica": rng.choice(s["objecoes"]), "celular": rng.choice(s["celular"])})
    rng.shuffle(personas)
    for i, p in enumerate(personas, 1):
        p["id"] = f"P{i:03d}"
    return personas


def hash_personas(ps: list[dict]) -> str:
    return hashlib.sha256(json.dumps(ps, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]


# ---------------------------------------------------------------- entradas
def ler_entrada(pasta: Path, limite: int = 12000) -> dict:
    if not pasta.is_dir():
        sys.exit(f"entrada não encontrada: {pasta}")
    textos, imagens = [], []
    for f in sorted(pasta.iterdir()):
        suf = f.suffix.lower()
        if suf in (".txt", ".md"):
            textos.append(f"[{f.name}]\n" + f.read_text(encoding="utf-8", errors="ignore"))
        elif suf in (".html", ".htm"):
            h = f.read_text(encoding="utf-8", errors="ignore")
            h = re.sub(r"(?is)<(script|style).*?</\1>", " ", h)
            textos.append(f"[{f.name} · texto visível]\n" + re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", h)).strip())
        elif suf in (".png", ".jpg", ".jpeg"):
            imagens.append(f)
    return {"nome": pasta.name, "texto": "\n\n".join(textos)[:limite], "imagens": imagens}


def b64(f: Path) -> str:
    return base64.b64encode(f.read_bytes()).decode()


# ---------------------------------------------------------------- provedores
class Provedor:
    def __init__(self, nome: str, cfg: dict, chave: str):
        self.nome, self.cfg, self.chave = nome, cfg, chave
        self.intervalo = 60.0 / max(1, cfg.get("rpm", 10))
        self.ultimo, self.lock = 0.0, threading.Lock()
        self.chamadas = self.falhas = 0
        self.seg = 0.0

    def esperar(self):
        with self.lock:
            dt = time.time() - self.ultimo
            if dt < self.intervalo:
                time.sleep(self.intervalo - dt)
            self.ultimo = time.time()

    def chamar(self, sistema: str, usuario: str, imagens: list[Path], max_tokens: int = 2200) -> tuple[int | str, str]:
        self.esperar()
        content = usuario if not imagens else [{"type": "text", "text": usuario}] + [
            {"type": "image_url", "image_url": {"url": "data:image/png;base64," + b64(i)}} for i in imagens]
        corpo = {"model": self.cfg["modelo"], "messages": [{"role": "system", "content": sistema}, {"role": "user", "content": content}],
                 "max_tokens": max_tokens, "temperature": 0.7}
        h = {"Content-Type": "application/json", "Authorization": "Bearer " + self.chave, "User-Agent": "painel-de-personas/1.0", **(self.cfg.get("headers") or {})}
        req = urllib.request.Request(self.cfg["base_url"].rstrip("/") + "/chat/completions", data=json.dumps(corpo).encode(), headers=h, method="POST")
        t0 = time.time()
        try:
            with urllib.request.urlopen(req, timeout=180) as r:
                d = json.loads(r.read().decode("utf-8", "ignore"))
            txt = d["choices"][0]["message"].get("content") or ""
            return 200, txt
        except urllib.error.HTTPError as e:
            return e.code, scrub(e.read().decode("utf-8", "ignore")[:300])
        except Exception as e:
            return "ERRO", scrub(f"{type(e).__name__}: {e}")[:300]
        finally:
            with _LOCK:
                self.chamadas += 1
                self.seg += time.time() - t0


def montar_provedores(modo: dict, env: dict, so: list[str] | None, com_imagem: bool) -> list[Provedor]:
    cfg = yml(RAIZ / "config" / "provedores.yaml")["provedores"]
    ps = []
    for nome, c in cfg.items():
        if so and nome not in so:
            continue
        if modo["nome"] not in c.get("modos", []):
            continue                                   # regra fixa: NVIDIA nunca em roteiro/vídeo/voz/rosto
        chave = env.get(c["chave_env"], "")
        if not chave:
            log(f"provedor {nome}: sem chave em {c['chave_env']} (ignorado)")
            continue
        ps.append(Provedor(nome, c, chave))
    if com_imagem:
        vis = [p for p in ps if p.cfg.get("aceita_imagem")]
        if vis:
            return vis
    return ps


# ---------------------------------------------------------------- prompts
def prompt_sistema(p: dict) -> str:
    return (f"Você é {p['nome']}, {p['idade']} anos, {p['ocupacao']}. {p['contexto']} Nível de consciência: {p['consciencia']}. "
            f"Dúvida que costuma ter: {p['objecao_tipica']}. Uso do celular: {p['celular']}. {p['postura']} "
            "Reaja como essa pessoa reagiria de verdade, em português simples e direto, sem ser educado(a) só por educação. "
            "Não mencione que é uma IA nem que isto é um teste. Responda só o que for pedido.")


def esquema(modo: dict, ab: bool) -> str:
    linhas = []
    for c in modo["campos"]:
        t = {"nota": "inteiro de 0 a 10 (0 = nada, 5 = parcial, 10 = forte) ou null se o material não permite avaliar", "bool": "true ou false", "texto": "texto curto"}[c["tipo"]]
        linhas.append(f'  "{c["nome"]}": {t}  // {c["desc"]}')
    corpo = ",\n".join(linhas)
    if not ab:
        return "Responda APENAS com um JSON válido, com estas chaves NESTA ORDEM (a objeção vem antes das notas):\n{\n" + corpo + "\n}"
    return ("Há DOIS materiais (Material 1 e Material 2). Responda APENAS com um JSON válido neste formato, com a objeção de cada material ANTES das notas:\n"
            '{\n "material_1": {\n' + corpo + '\n },\n "material_2": {\n' + corpo + '\n },\n'
            ' "preferiu": "1" ou "2" ou "empate"  // qual você preferiria ver/usar, e por quê em "preferiu_motivo",\n "preferiu_motivo": texto curto\n}')


def prompt_usuario(modo: dict, mats: list[dict]) -> str:
    ab = len(mats) == 2
    partes = [modo["pergunta"].strip()]
    for i, m in enumerate(mats, 1):
        partes.append((f"--- Material {i} ---\n" if ab else "--- Material ---\n") + (m["texto"] or "(sem texto; veja a imagem)"))
    partes.append(esquema(modo, ab))
    return "\n\n".join(partes)


# ---------------------------------------------------------------- validação
def extrair_json(txt: str):
    a, b = txt.find("{"), txt.rfind("}")
    if a < 0 or b <= a:
        return None
    try:
        return json.loads(txt[a:b + 1])
    except ValueError:
        return None


def valida_bloco(modo: dict, d) -> str:
    if not isinstance(d, dict):
        return "não é objeto"
    for c in modo["campos"]:
        v = d.get(c["nome"], "__falta__")
        if v == "__falta__":
            return f"falta {c['nome']}"
        if c["tipo"] == "nota" and not (v is None or (isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v <= 10)):
            return f"nota inválida em {c['nome']}"
        if c["tipo"] == "bool" and not isinstance(v, bool):
            return f"bool inválido em {c['nome']}"
        if c["tipo"] == "texto" and not isinstance(v, str):
            return f"texto inválido em {c['nome']}"
    return ""


def valida(modo: dict, d, ab: bool) -> str:
    if not ab:
        return valida_bloco(modo, d)
    if not isinstance(d, dict):
        return "não é objeto"
    for k in ("material_1", "material_2"):
        e = valida_bloco(modo, d.get(k))
        if e:
            return f"{k}: {e}"
    if str(d.get("preferiu")) not in ("1", "2", "empate"):
        return "preferiu inválido"
    return ""


# ---------------------------------------------------------------- execução
def avaliar_persona(i: int, persona: dict, modo: dict, mats: list[dict], provs: list[Provedor], semente: int, ab: bool, estat: dict) -> dict:
    rng = random.Random(f"{semente}|{persona['id']}|ordem")
    ordem = list(range(len(mats)))
    if ab:
        rng.shuffle(ordem)                              # A/B em ordem aleatória por persona
    mostrados = [mats[k] for k in ordem]
    usuario = prompt_usuario(modo, mostrados)
    imagens = [im for m in mostrados for im in m["imagens"]] if modo.get("usa_imagem") else []
    rotacao = provs[i % len(provs):] + provs[: i % len(provs)]
    erros = []
    for pv in rotacao:
        if getattr(pv, "_r", None) and (pv._r["esgotado"] or time.time() < pv._r["aberto_ate"]):
            continue                                    # v2.2: pula provedor fora do ar sem gastar tempo
        usa_img = imagens if pv.cfg.get("aceita_imagem") else []
        for tentativa in (1, 2):
            u = usuario if tentativa == 1 else usuario + "\n\nSua resposta anterior não era um JSON válido no formato pedido. Responda de novo, só com o JSON."
            s, txt = pv.chamar(prompt_sistema(persona), u, usa_img)
            if s != 200:
                erros.append(f"{pv.nome}:{s}")
                with _LOCK:
                    pv.falhas += 1
                if s == "INDISPONIVEL":
                    break                               # v2.2: disjuntor aberto/cota esgotada: nem tenta, vai ao próximo
                espera = getattr(pv, "espera_sugerida", lambda: 20)()
                if s in (429, 500, 502, 503, "ERRO", "VAZIO") and tentativa == 1 and espera:
                    time.sleep(espera)                  # 1 nova tentativa no mesmo provedor antes de trocar
                    continue
                break                                   # persistiu: passa ao próximo provedor
            d = extrair_json(txt)
            motivo = valida(modo, d, ab)
            if not motivo:
                return {"persona": persona, "provedor": pv.nome, "modelo": pv.cfg["modelo"], "ordem": ordem, "imagem": bool(usa_img),
                        "resposta": d, "ok": True, "erros": erros}
            erros.append(f"{pv.nome}:formato({motivo})")
            with _LOCK:
                pv.falhas += 1
    with _LOCK:
        estat["falhas_persona"] += 1
    return {"persona": persona, "provedor": None, "modelo": None, "ordem": ordem, "imagem": False, "resposta": None, "ok": False, "erros": erros}


def notas_de(modo: dict, bloco: dict) -> dict:
    return {k: bloco.get(k) for k in modo["notas"] if isinstance(bloco.get(k), (int, float))}


def por_material(modo: dict, res: list[dict], ab: bool) -> list[list[dict]]:
    """Devolve, para cada material (índice original), a lista de blocos avaliados com a persona anexada."""
    n = 2 if ab else 1
    out = [[] for _ in range(n)]
    for r in res:
        if not r["ok"]:
            continue
        if ab:
            for pos, orig in enumerate(r["ordem"]):
                out[orig].append({"persona": r["persona"], "dados": r["resposta"][f"material_{pos + 1}"]})
        else:
            out[0].append({"persona": r["persona"], "dados": r["resposta"]})
    return out


def media_notas(modo: dict, d: dict) -> float | None:
    v = list(notas_de(modo, d).values())
    return statistics.mean(v) if v else None


def resumo_material(modo: dict, blocos: list[dict]) -> dict:
    campos = [c["nome"] for c in modo["campos"] if c["tipo"] == "nota"]
    out = {"n": len(blocos), "mediana": {}, "por_segmento": {}, "nota_painel": None, "taxa": None}
    for c in campos:
        v = [b["dados"][c] for b in blocos if isinstance(b["dados"].get(c), (int, float))]
        out["mediana"][c] = statistics.median(v) if v else None
    segs = sorted({b["persona"]["segmento"] for b in blocos})
    for s in segs:
        out["por_segmento"][s] = {}
        for c in campos:
            v = [b["dados"][c] for b in blocos if b["persona"]["segmento"] == s and isinstance(b["dados"].get(c), (int, float))]
            out["por_segmento"][s][c] = {"mediana": statistics.median(v), "min": min(v), "max": max(v), "n": len(v)} if v else None
    medias = [m for m in (media_notas(modo, b["dados"]) for b in blocos) if m is not None]
    out["nota_painel"] = round(statistics.mean(medias), 2) if medias else None
    out["desvio"] = round(statistics.pstdev(medias), 2) if len(medias) > 1 else None
    t = modo["taxa"]
    v = [b["dados"][t["campo"]] for b in blocos if isinstance(b["dados"].get(t["campo"]), (int, float))]
    out["taxa"] = round(100 * sum(1 for x in v if x >= t["limiar"]) / len(v), 1) if v else None
    out["uniforme"] = out["desvio"] is not None and out["desvio"] < 1.0
    return out


def sintese_modelo(prov: list[Provedor], tarefa: str, dados: str, max_tokens: int = 1500) -> str:
    """Uma chamada extra (agrupar objeções / veredito). Se falhar, devolve '' e o relatório usa a regra simples."""
    for pv in prov:
        s, txt = pv.chamar("Você é um analista de pesquisa. Responda em português, direto, sem inventar dados.", tarefa + "\n\n" + dados, [], max_tokens)
        if s == 200 and txt.strip():
            return txt.strip()
    return ""


def montar_relatorio(args, modo, publico, mats, res, personas, provs, estat, semente, h, tempo) -> tuple[str, dict]:
    ab = len(mats) == 2
    grupos = por_material(modo, res, ab)
    resumos = [resumo_material(modo, g) for g in grupos]
    ok = sum(1 for r in res if r["ok"])
    L = [f"# Painel de personas: modo {modo['nome']} · {publico['nome']} · {' vs '.join(m['nome'] for m in mats)}",
         "", f"> **REAÇÃO SIMULADA, não depoimento e não previsão de venda.** Teste real com R$ pequeno continua sendo a verdade.", "",
         f"- Data: {datetime.now():%Y-%m-%d %H:%M} · n={len(personas)} ({ok} respostas válidas, {len(res) - ok} falhas) · semente {semente} · hash das personas {h}",
         f"- Painel por segmento: " + ", ".join(f"{s['rotulo']} {sum(1 for p in personas if p['segmento'] == s['id'])}" for s in publico["segmentos"]),
         f"- Imagem lida por: {sum(1 for r in res if r['imagem'])}/{len(res)} personas (as demais avaliaram só o texto)"]
    for m in mats:
        if modo.get("usa_imagem") and not m["imagens"]:
            L.append(f"- ⚠ Material '{m['nome']}' sem imagem: cobertura só de texto.")
    for m, r in zip(mats, resumos):
        if r["uniforme"]:
            L.append(f"- 🔴 ALERTA painel uniforme demais em '{m['nome']}' (desvio das notas {r['desvio']} < 1,0): o modelo pode estar repetindo a mesma resposta.")
    # objeções e citações
    obj = []
    for g in grupos:
        for b in g:
            o = (b["dados"].get("objecao") or "").strip()
            if o:
                obj.append((b["persona"]["id"], b["persona"]["rotulo_segmento"], o))
    dados_sint = "\n".join(f"{i} ({s}): {o}" for i, s, o in obj[:80])
    agrup = sintese_modelo(provs, "Agrupe estas objeções de um painel simulado nas 5 mais frequentes. Para cada grupo: título curto, contagem aproximada, e UMA citação literal da lista. Máximo 5 grupos.", dados_sint) if obj else ""
    resumo_txt = "\n".join(f"Material {m['nome']}: nota_painel {r['nota_painel']}, medianas {r['mediana']}, {modo['taxa']['rotulo']} {r['taxa']}%" for m, r in zip(mats, resumos))
    frases = [(b["persona"]["id"], b["dados"].get("frase_que_prendeu", "")) for g in grupos for b in g if (b["dados"].get("frase_que_prendeu") or "").strip()]
    conf = [(b["persona"]["id"], b["dados"].get("confusao", "")) for g in grupos for b in g if (b["dados"].get("confusao") or "").strip()]
    verd = sintese_modelo(provs, "Escreva um veredito em EXATAMENTE 3 linhas curtas para quem vai decidir o que mudar primeiro nesta peça (ou qual versão usar), "
                          "usando só estes números e reações. Linha 1: o que mudar primeiro. Linha 2: o que está funcionando. Linha 3: o maior risco. "
                          "Termine lembrando que é simulação.", resumo_txt + "\n\nObjeções:\n" + dados_sint[:3000] + "\n\nConfusões:\n" + "\n".join(f"{a}: {b}" for a, b in conf[:20]), 2000)
    L += ["", "## 1. Veredito (gerado por modelo a partir dos números abaixo; revisar)", verd or "(não foi possível gerar o veredito automático; leia os números abaixo)"]
    L += ["", "## 2. Notas"]
    for m, r in zip(mats, resumos):
        L += [f"### {m['nome']}", f"- Nota do painel (média das notas): **{r['nota_painel']}** · desvio {r['desvio']} · {modo['taxa']['rotulo']}: **{r['taxa']}%** (n={r['n']})",
              "- Medianas: " + ", ".join(f"{k} {v}" for k, v in r["mediana"].items()), "", "| segmento | " + " | ".join(modo["notas"]) + " |", "|---|" + "---|" * len(modo["notas"])]
        for s, d in r["por_segmento"].items():
            L.append(f"| {s} | " + " | ".join((f"{d[c]['mediana']} ({d[c]['min']}–{d[c]['max']})" if d.get(c) else "—") for c in modo["notas"]) + " |")
        L.append("")
    L += ["## 3. Top 5 objeções (agrupadas por modelo; citações simuladas)", agrup or "\n".join(f"- {i} ({s}): {o}" for i, s, o in obj[:5]) or "(sem objeções)"]
    L += ["", "## 4. O que confundiu (trecho exato citado pelas personas)"] + ([f"- {i}: {c}" for i, c in conf[:10]] or ["- (ninguém apontou)"])
    L += ["", "## 5. Frase que mais prendeu"]
    cont = {}
    for _, f in frases:
        cont[f.strip().lower()] = cont.get(f.strip().lower(), 0) + 1
    L += [f"- ({n}x) {f}" for f, n in sorted(cont.items(), key=lambda x: -x[1])[:5]] or ["- (nenhuma)"]
    pref = {"1": 0, "2": 0, "empate": 0}
    if ab:
        for r in res:
            if r["ok"]:
                p = str(r["resposta"]["preferiu"])
                if p in ("1", "2"):
                    pref[str(r["ordem"][int(p) - 1] + 1)] += 1
                else:
                    pref["empate"] += 1
        L += ["", "## 6. A vs B", f"- Preferência por persona: **{mats[0]['nome']} {pref['1']}** · **{mats[1]['nome']} {pref['2']}** · empate {pref['empate']}",
              f"- Nota do painel: {mats[0]['nome']} {resumos[0]['nota_painel']} · {mats[1]['nome']} {resumos[1]['nota_painel']}"]
        for c in [c["nome"] for c in modo["campos"] if c["tipo"] == "nota"]:
            a, b = resumos[0]["mediana"].get(c), resumos[1]["mediana"].get(c)
            if a is not None and b is not None:
                L.append(f"- {c}: " + (f"{mats[0]['nome']} ganhou ({a} x {b})" if a > b else f"{mats[1]['nome']} ganhou ({b} x {a})" if b > a else f"empate ({a})"))
    L += ["", f"## {7 if ab else 6}. Custo", "| provedor | modelo | chamadas | falhas | tempo (s) |", "|---|---|---|---|---|"]
    for p in provs:
        L.append(f"| {p.nome} | {p.cfg['modelo']} | {p.chamadas} | {p.falhas} | {round(p.seg)} |")
    L += [f"", f"Tempo total: {round(tempo)} s · personas sem resposta válida: {estat['falhas_persona']}"]
    if any(not r["ok"] for r in res):
        L.append("- Erros por persona sem resposta: " + "; ".join(f"{r['persona']['id']}: {','.join(r['erros'])[:120]}" for r in res if not r["ok"])[:600])
    L += ["", "Aviso: simulação, não prova de venda. As notas não são probabilidades de compra."]
    meta = {"resumos": resumos, "pref": pref, "ab": ab, "ok": ok, "n": len(personas), "hash": h}
    return "\n".join(L) + "\n", meta


def registrar(args, modo, publico, mats, meta, provs):
    f = RAIZ / "resultados" / "registro.csv"
    novo = not f.is_file()
    par = f"{datetime.now():%Y%m%d%H%M}-{modo['nome']}" if meta["ab"] else ""
    with open(f, "a", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        if novo:
            w.writerow(["data", "area", "modo", "peca", "modelos", "n", "nota_painel", "metrica_real", "data_metrica", "par"])
        for m, r in zip(mats, meta["resumos"]):
            w.writerow([f"{datetime.now():%Y-%m-%d}", publico.get("area", ""), modo["nome"], m["nome"], "+".join(p.cfg["modelo"] for p in provs),
                        r["n"], r["nota_painel"], "", "", par])


def relatorio_areas():
    f = RAIZ / "resultados" / "registro.csv"
    if not f.is_file():
        sys.exit("sem registro")
    rows = list(csv.DictReader(open(f, encoding="utf-8")))
    pares = {}
    for r in rows:
        if r["par"] and r["metrica_real"] not in ("", None):
            pares.setdefault((r["area"], r["par"]), []).append(r)
    stats = {}
    for (area, _), rs in pares.items():
        if len(rs) == 2:
            a, b = rs
            ok = (float(a["nota_painel"]) - float(b["nota_painel"])) * (float(a["metrica_real"]) - float(b["metrica_real"])) > 0
            s = stats.setdefault(area, [0, 0])
            s[0] += 1
            s[1] += int(ok)
    L = ["# Calibração por área (o painel acertou a ORDEM de qual peça foi melhor?)", "",
         "Só chamo uma área de 'confiável' com ≥5 comparações e ≥70% de acerto. Preencha `metrica_real` e `data_metrica` em resultados/registro.csv (mesma `par`, 2 linhas).", "",
         "| área | comparações | acertos | % | status |", "|---|---|---|---|---|"]
    for area, (n, a) in stats.items():
        L.append(f"| {area} | {n} | {a} | {round(100 * a / n)} | {'confiável' if n >= 5 and a / n >= 0.7 else 'em calibração (não usar para prever)'} |")
    if not stats:
        L.append("| (nenhuma comparação com métrica real ainda) | | | | |")
    (RAIZ / "resultados" / "relatorio_areas.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    print("\n".join(L))


def verificar_chaves():
    carregar_env()
    achados = 0
    alvos = [p for d in ("saidas", "resultados", "personas") for p in (RAIZ / d).rglob("*") if p.is_file()] + list((RAIZ / "docs").rglob("*.md")) + [RAIZ / "README.md", RAIZ / "painel.py"] + list((RAIZ / "config").rglob("*.yaml"))
    for p in alvos:
        t = p.read_text(encoding="utf-8", errors="ignore")
        for v in SEGREDOS:
            if v in t:
                achados += 1
                print("CHAVE ENCONTRADA em", p)
    print(f"{len(alvos)} arquivos verificados, {len(SEGREDOS)} chaves conhecidas, ocorrências: {achados}")
    return achados


def main():
    ap = argparse.ArgumentParser(description="Painel de Personas v1")
    ap.add_argument("--modo", choices=[p.stem for p in (RAIZ / "config" / "modos").glob("*.yaml")])
    ap.add_argument("--publico")
    ap.add_argument("--entrada")
    ap.add_argument("--entrada-b")
    ap.add_argument("--n", type=int, default=20)
    ap.add_argument("--semente", type=int, default=42)
    ap.add_argument("--provedores", help="lista separada por vírgula (padrão: todos os permitidos no modo)")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--gerar-personas", action="store_true")
    ap.add_argument("--verificar-chaves", action="store_true")
    ap.add_argument("--relatorio-areas", action="store_true")
    ap.add_argument("--sem-registro", action="store_true", help="não grava no registro de calibração")
    args = ap.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if args.verificar_chaves:
        sys.exit(1 if verificar_chaves() else 0)
    if args.relatorio_areas:
        return relatorio_areas()
    if not args.publico:
        ap.error("--publico é obrigatório")
    publico = yml(RAIZ / "publicos" / f"{args.publico}.yaml")
    personas = gerar_personas(publico, args.n, args.semente)
    h = hash_personas(personas)
    (RAIZ / "personas").mkdir(exist_ok=True)
    (RAIZ / "personas" / f"{publico['nome']}-n{args.n}-s{args.semente}.json").write_text(json.dumps(personas, ensure_ascii=False, indent=1), encoding="utf-8")
    if args.gerar_personas:
        print(f"{len(personas)} personas, hash {h}")
        return
    if not (args.modo and args.entrada):
        ap.error("--modo e --entrada são obrigatórios")
    env = carregar_env()
    modo = yml(RAIZ / "config" / "modos" / f"{args.modo}.yaml")
    mats = [ler_entrada(RAIZ / args.entrada if not Path(args.entrada).is_absolute() else Path(args.entrada))]
    if args.entrada_b:
        mats.append(ler_entrada(RAIZ / args.entrada_b if not Path(args.entrada_b).is_absolute() else Path(args.entrada_b)))
    ab = len(mats) == 2
    provs = montar_provedores(modo, env, args.provedores.split(",") if args.provedores else None, modo.get("usa_imagem", False) and all(m["imagens"] for m in mats))
    if not provs:
        sys.exit("nenhum provedor disponível (verifique config/provedores.yaml e o .env)")
    log(f"personas {len(personas)} (hash {h}) · provedores {[p.nome for p in provs]} · modo {modo['nome']} · {'A/B' if ab else 'simples'}")
    estat = {"falhas_persona": 0}
    t0 = time.time()
    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as ex:
        futs = [ex.submit(avaliar_persona, i, p, modo, mats, provs, args.semente, ab, estat) for i, p in enumerate(personas)]
        res = []
        for i, f in enumerate(futs, 1):
            res.append(f.result())
            if i % 5 == 0:
                log(f"{i}/{len(personas)} personas")
    tempo = time.time() - t0
    md, meta = montar_relatorio(args, modo, publico, mats, res, personas, provs, estat, args.semente, h, tempo)
    (RAIZ / "saidas").mkdir(exist_ok=True)
    nome = f"{datetime.now():%Y-%m-%d} - {modo['nome']} - {publico['nome']} - {' vs '.join(m['nome'] for m in mats)}"
    base = RAIZ / "saidas" / nome
    if base.with_suffix(".md").exists():
        base = RAIZ / "saidas" / f"{nome} ({datetime.now():%H%M})"
    base.with_suffix(".md").write_text(scrub(md), encoding="utf-8")
    base.with_suffix(".json").write_text(scrub(json.dumps({"meta": meta, "respostas": res}, ensure_ascii=False, indent=1, default=str)), encoding="utf-8")
    if not args.sem_registro:
        registrar(args, modo, publico, mats, meta, provs)
    log(f"relatório: {base.with_suffix('.md')}")
    print(scrub(md[:1800]))


if __name__ == "__main__":
    main()
