"""Rodada v2: Fase 1 (avaliação cega) -> Fase 2 (sala de debate com moderador) -> pacote para a Fase 3 (varredura final, que NÃO é automática)."""
from __future__ import annotations

import hashlib
import inspect
import json
import re
import shutil
import statistics
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

import painel as P
from painel_v2 import nucleos as N
from painel_v2 import projeto as J
from painel_v2 import provedores_v2 as PV

RAIZ = Path(__file__).resolve().parent.parent
CTX = {"boletim": "", "memoria": {}}          # lido por prompt_sistema_v2 (a v1 não usa)


# ------------------------------------------------------------------ prompts
def prompt_sistema_v2(p: dict) -> str:
    nuc = p.get("nucleo") or {}
    base = (f"Você é {p['nome']}, {p['idade']} anos, {p['ocupacao']}. {p['contexto']} Nível de consciência: {p['consciencia']}. "
            f"Dúvida que costuma ter: {p['objecao_tipica']}. Uso do celular: {p['celular']}. {p['postura']} ")
    if nuc:
        base += (f"Sua personalidade: {nuc['resumo']} Você costuma falar assim: " + " / ".join(f'"{f}"' for f in nuc["jeito_de_falar"]) + ". "
                 f"Seus vieses: {'; '.join(nuc['vieses'])}. ")
    if CTX.get("boletim"):
        base += f"\nO QUE ESTÁ ACONTECENDO AGORA (você sabe disto, e só disto além do material):\n{CTX['boletim'][:2200]}\n"
    mem = CTX["memoria"].get(p["id"])
    if mem:
        base += mem + " "
    return (base + "Reaja como essa pessoa reagiria de verdade, em português simples e direto, sem ser educado(a) só por educação. "
            "A personalidade aparece no JEITO de reagir; NÃO invente fatos, números, preços ou notícias que não estejam no material ou no boletim. "
            "Não mencione que é uma IA nem que isto é um teste. Responda só o que for pedido.")


_prompt_usuario_v1 = P.prompt_usuario


def prompt_usuario_v2(modo: dict, mats: list[dict]) -> str:
    """Igual à v1, mais um aviso de qual imagem anexa é de qual material (a v1 anexava as imagens sem dizer de quem eram)."""
    base = _prompt_usuario_v1(modo, mats)
    if modo.get("usa_imagem") and any(m["imagens"] for m in mats):
        if len(mats) == 2:
            ordem = "; ".join(f"Material {i}: {len(m['imagens'])} imagem(ns)" for i, m in enumerate(mats, 1))
            nota = f"IMAGENS ANEXAS (na mesma ordem dos materiais: {ordem}). São quadros do vídeo nos primeiros segundos (0 s e 2 s): o que aparece na tela quando o vídeo começa."
        else:
            nota = f"IMAGENS ANEXAS: {len(mats[0]['imagens'])} quadro(s) do vídeo nos primeiros segundos: o que aparece na tela quando o vídeo começa."
        return nota + "\n\n" + base
    return base


def versao_prompts() -> str:
    txt = "".join(inspect.getsource(f) for f in (prompt_sistema_v2, P.prompt_usuario, P.esquema))
    f = RAIZ / "config" / "prompts_versao.txt"
    return hashlib.sha256((txt + (f.read_text(encoding="utf-8") if f.is_file() else "")).encode()).hexdigest()[:12]


def _instrumentar(pv):
    orig = pv.chamar
    pv.tok_in = pv.tok_out = 0

    def chamar(sistema, usuario, imagens, max_tokens=2200):
        s, txt = orig(sistema, usuario, imagens, max_tokens)
        with P._LOCK:
            pv.tok_in += (len(sistema) + len(usuario)) // 4
            pv.tok_out += len(txt or "") // 4
        return s, txt
    pv.chamar = chamar
    return pv


# ------------------------------------------------------------------ fase 1
def _nota_persona(modo: dict, r: dict, ab: bool) -> float | None:
    if not r["ok"]:
        return None
    blocos = [r["resposta"][f"material_{i + 1}"] for i in range(2)] if ab else [r["resposta"]]
    v = [m for m in (P.media_notas(modo, b) for b in blocos) if m is not None]
    return statistics.mean(v) if v else None


def _textos(r: dict, ab: bool) -> str:
    if not r["ok"]:
        return ""
    blocos = [r["resposta"][f"material_{i + 1}"] for i in range(2)] if ab else [r["resposta"]]
    return " ".join(str(v) for b in blocos for k, v in b.items() if isinstance(v, str)).lower()


def fase1(personas, modo, mats, provs_livres, provs_claude, claude_ids, semente, workers):
    ab = len(mats) == 2
    estat = {"falhas_persona": 0}

    def uma(i, p):
        lista = ([provs_claude] + provs_livres) if p["id"] in claude_ids and provs_claude else provs_livres
        return P.avaliar_persona(0 if p["id"] in claude_ids else i, p, modo, mats, lista, semente, ab, estat)
    with ThreadPoolExecutor(max_workers=max(1, workers)) as ex:
        futs = [ex.submit(uma, i, p) for i, p in enumerate(personas)]
        res = []
        for k, f in enumerate(futs, 1):
            res.append(f.result())
            if k % 5 == 0 or k == len(futs):
                ok = sum(1 for r in res if r["ok"])
                P.log(f"fase 1: {k}/{len(futs)} personas ({ok} válidas, {k - ok} falhas)")
    # v2.2: 2ª passada para quem falhou por limite, se algum provedor voltar em até 5 min
    from painel_v2 import ritmo as RT
    falhas = [k for k, r in enumerate(res) if not r["ok"]]
    todos = provs_livres + ([provs_claude] if provs_claude else [])
    espera = RT.proxima_reabertura(todos) if falhas else None
    if falhas and espera is not None and espera <= 300:
        P.log(f"2ª passada: {len(falhas)} personas; esperando {int(espera)} s")
        time.sleep(espera + 1)
        with ThreadPoolExecutor(max_workers=max(1, workers)) as ex:
            novos = list(ex.map(lambda k: uma(k, personas[k]), falhas))
        for k, r in zip(falhas, novos):
            if r["ok"]:
                res[k] = r
        P.log(f"2ª passada: recuperou {sum(1 for r in novos if r['ok'])} de {len(falhas)}")
    estat["falhas_persona"] = sum(1 for r in res if not r["ok"])
    return res, estat


# ------------------------------------------------------------------ fase 2: debate
def selecionar_debate(personas, res, modo, ab, tamanho=12):
    nota = {r["persona"]["id"]: _nota_persona(modo, r, ab) for r in res}
    ok = [p for p in personas if nota.get(p["id"]) is not None]
    med = statistics.median([nota[p["id"]] for p in ok]) if ok else 5

    def top(seg, k, maior=True, excl=()):
        c = sorted([p for p in ok if p["segmento"] == seg and p["id"] not in excl], key=lambda p: nota[p["id"]], reverse=maior)
        return c[:k]
    esc, regra = [], []

    def add(lista, rotulo):
        for p in lista:
            if p["id"] not in {e["id"] for e in esc}:
                esc.append(p)
        regra.append(f"{rotulo}: {len(lista)}")
    alvo = [p for p in ok if p["segmento"] == "alvo"]
    gostaram = sorted([p for p in alvo if nota[p["id"]] >= med], key=lambda p: -nota[p["id"]])
    nao = sorted([p for p in alvo if nota[p["id"]] < med], key=lambda p: nota[p["id"]])
    add(gostaram[:4], "alvo que gostaram")
    add(nao[:3], "alvo que não gostaram")
    cet = sorted([p for p in ok if p["segmento"] == "cetico"], key=lambda p: nota[p["id"]])
    add(([cet[0], cet[-1]] if len(cet) >= 2 else cet[:2]), "céticos (mais duro e mais brando)")
    viz = sorted([p for p in ok if p["segmento"] == "vizinho"], key=lambda p: abs(nota[p["id"]] - med))
    fora = sorted([p for p in ok if p["segmento"] == "fora"], key=lambda p: abs(nota[p["id"]] - med))
    add(viz[:1], "vizinho (mais perto da mediana)")
    add(fora[:1], "fora do público (mais perto da mediana)")
    ordenados = sorted(ok, key=lambda p: nota[p["id"]])
    ids = {e["id"] for e in esc}
    mais_pro = next((p for p in reversed(ordenados) if p["id"] not in ids), None)
    add([mais_pro] if mais_pro else [], "o mais entusiasmado")
    ids = {e["id"] for e in esc}
    mais_contra = next((p for p in ordenados if p["id"] not in ids), None)
    add([mais_contra] if mais_contra else [], "o mais contrário")
    for p in sorted(ok, key=lambda p: abs(nota[p["id"]] - med)):      # completa os grupos que faltaram pelos mais próximos da mediana
        if len(esc) >= tamanho:
            break
        if p["id"] not in {e["id"] for e in esc}:
            esc.append(p)
            regra.append(f"complemento {p['id']} (grupo sem gente suficiente)")
    return esc[:tamanho], nota, "; ".join(regra)


def _json(txt: str):
    return P.extrair_json(txt or "")


def debate(esc, nota, res, modo, mats, provs_livres, prov_claude, mod_prov, cfg, projeto, sala_prov=None, desemp=None):
    """3 rodadas conduzidas por um moderador neutro. Cada persona usa o MESMO provedor que a avaliou."""
    por_nome = {p.nome: p for p in provs_livres + ([prov_claude] if prov_claude else [])}
    res_por_id = {r["persona"]["id"]: r for r in res}
    mat = "\n\n".join((f"--- Material {i} ---\n" if len(mats) == 2 else "--- Material ---\n") + (m["texto"] or "(sem texto)")[:5000] for i, m in enumerate(mats, 1))
    ata = {"participantes": [], "abertura": {}, "pares": [], "confronto": {}, "fechamento": {}, "moderador_resumo": ""}

    def falar(p, prompt, tentativa_json=False):
        r = res_por_id.get(p["id"], {})
        ordem = [sala_prov] if sala_prov else []                 # 8.2: a sala roda no Claude; se falhar cai para quem avaliou e depois os grátis
        ordem += [por_nome[r["provedor"]]] if r.get("provedor") in por_nome else []
        ordem += [x for x in provs_livres if x not in ordem]
        for pv in ordem:
            s, txt = pv.chamar(prompt_sistema_v2(p), prompt, [], cfg["debate"]["max_tokens_turno"])
            if s == 200 and txt.strip():
                return pv.nome, txt.strip()
        return None, "(sem resposta)"
    ex = ThreadPoolExecutor(max_workers=4)
    try:
        for p in esc:
            r = res_por_id[p["id"]]
            d = r["resposta"] if len(mats) == 1 else r["resposta"]["material_1"]
            ata["participantes"].append({"id": p["id"], "nome": p["nome"], "segmento": p["segmento"], "nota": round(nota[p["id"]], 2), "provedor": r.get("provedor"),
                                         "desempenho": (desemp or {}).get(p["id"], {}).get("nota"), "sala": sala_prov.nome if sala_prov else r.get("provedor")})
            p["_resumo_aval"] = f"nota média {round(nota[p['id']], 1)}; objeção: {str(d.get('objecao', ''))[:200]}; frase que prendeu: {str(d.get('frase_que_prendeu', ''))[:160]}"
        # 1. abertura
        def abre(p):
            return p["id"], falar(p, f"[[TAREFA:abertura]]\nVocê está numa sala de debate sobre o material abaixo. Antes, sozinho(a), você avaliou: {p['_resumo_aval']}.\n{mat}\n\n"
                                     "Em NO MÁXIMO 2 frases, no seu jeito de falar, diga qual é a sua posição. Use só fatos do material ou do boletim.")
        for pid, (prov, txt) in ex.map(abre, esc):
            ata["abertura"][pid] = {"provedor": prov, "texto": txt}
        respondeu = sum(1 for v in ata["abertura"].values() if v["provedor"])
        minimo = min(cfg["debate"].get("minimo_abertura", 8), len(esc))
        if respondeu < minimo:                                   # v2.2: portão: sem quórum, o debate não acontece e não gasta mais
            ata["invalido"] = f"só {respondeu} de {len(esc)} responderam a abertura (mínimo {minimo}): DEBATE CANCELADO"
            P.log(ata["invalido"])
            return ata
        # 2. confronto, pares escolhidos pelo moderador
        lista = "\n".join(f"{p['id']} ({p['nome']}, {p['segmento']}, nota {round(nota[p['id']], 1)}): {ata['abertura'][p['id']]['texto']}" for p in esc)
        _, tj = mod_prov.chamar("Você é um moderador NEUTRO de um debate entre pessoas comuns sobre um material. Não dê opinião sobre o material.",
                                "[[TAREFA:pares]]\nJunte opostos em pares (quem defende x quem ataca). Todos precisam estar em algum par; pode haver um trio. Para cada um, "
                                'cite em 1 frase o argumento específico dele que o outro deve rebater. Responda SÓ com JSON: {"pares":[{"a":"Pxxx","b":"Pyyy","argumento_a":"...","argumento_b":"..."}]}\n\n' + lista, [], 900)
        ids = {p["id"] for p in esc}
        pares = []
        dj = _json(tj) or {}
        usados = set()
        for pr in dj.get("pares", []) if isinstance(dj, dict) else []:
            if isinstance(pr, dict) and pr.get("a") in ids and pr.get("b") in ids and pr["a"] != pr["b"] and pr["a"] not in usados and pr["b"] not in usados:
                pares.append(pr)
                usados |= {pr["a"], pr["b"]}
        resto = sorted([p for p in esc if p["id"] not in usados], key=lambda p: nota[p["id"]])    # moderador falhou ou esqueceu alguém: opostos pelas notas
        while len(resto) >= 2:
            a, b = resto.pop(0), resto.pop(-1)
            pares.append({"a": a["id"], "b": b["id"], "argumento_a": ata["abertura"][a["id"]]["texto"][:200], "argumento_b": ata["abertura"][b["id"]]["texto"][:200], "fallback": True})
        if resto:
            a = resto[0]
            b = next(p for p in esc if p["id"] != a["id"])
            pares.append({"a": a["id"], "b": b["id"], "argumento_a": ata["abertura"][a["id"]]["texto"][:200], "argumento_b": ata["abertura"][b["id"]]["texto"][:200], "fallback": True})
        ata["pares"] = pares
        por_id = {p["id"]: p for p in esc}
        tarefas = []
        for pr in pares:
            tarefas.append((por_id[pr["a"]], por_id[pr["b"]], pr.get("argumento_b", "")))
            tarefas.append((por_id[pr["b"]], por_id[pr["a"]], pr.get("argumento_a", "")))

        def rebate(t):
            p, outro, arg = t
            return p["id"], falar(p, f"[[TAREFA:confronto]]\nO moderador te colocou frente a {outro['nome']}, que disse: \"{arg}\".\nMaterial:\n{mat}\n\n"
                                     "Responda a ESSE argumento específico, em até 3 frases, citando o trecho do material em que você se apoia. Só fatos do material ou do boletim.")
        for pid, (prov, txt) in ex.map(rebate, tarefas):
            ata["confronto"][pid] = {"provedor": prov, "texto": txt}
        # 3. fechamento
        resumo = "\n".join(f"{p['nome']}: {ata['abertura'][p['id']]['texto']} | respondeu: {ata['confronto'].get(p['id'], {}).get('texto', '')}" for p in esc)

        def fecha(p):
            prov, txt = falar(p, f"[[TAREFA:fechamento]]\nResumo do debate:\n{resumo[:6000]}\n\nAgora, depois de ouvir todo mundo: você mudou de ideia? Responda SÓ com JSON: "
                                 '{"mudou": true ou false, "motivo": "qual argumento ESPECÍFICO de quem te fez mudar, ou por que você manteve a opinião", "nota_final": inteiro de 0 a 10}')
            return p["id"], prov, _json(txt) or {"mudou": None, "motivo": txt[:200], "nota_final": None}
        for pid, prov, d in ex.map(fecha, esc):
            ata["fechamento"][pid] = {"provedor": prov, **d}
    finally:
        ex.shutdown()
    _, resumo_mod = mod_prov.chamar("Você é um moderador NEUTRO. Resuma o debate sem opinar sobre o material.",
                                     "[[TAREFA:moderador_resumo]]\nEm até 8 linhas: onde houve acordo, onde houve conflito, quem mudou de ideia e por qual argumento, e quais argumentos são os mais úteis para melhorar a peça.\n\n"
                                     + "\n".join(f"{p['nome']}: abertura={ata['abertura'][p['id']]['texto']} | resposta={ata['confronto'].get(p['id'], {}).get('texto', '')} | fechamento={ata['fechamento'][p['id']]}" for p in esc)[:9000], [], 900)
    ata["moderador_resumo"] = resumo_mod.strip()
    return ata


def checar_fatos(ata, mats, boletim, verif_prov):
    mat = "\n\n".join((m["texto"] or "")[:5000] for m in mats)
    # conferência DETERMINÍSTICA de números (8.3): vale mesmo se o verificador falhar
    from painel_v2 import desempenho as D
    base = mat + "\n" + (boletim or "")
    det = []
    for fase in ("abertura", "confronto"):
        for pid, d in ata[fase].items():
            for n in (D.numeros_sem_base(d["texto"], base) if mat.strip() else []):
                det.append({"quem": pid, "trecho": d["texto"][:60], "motivo": f"número {n} não está no material nem no boletim (conferência automática)"})
    turnos = []
    for fase in ("abertura", "confronto"):
        for pid, d in ata[fase].items():
            turnos.append(f"[{fase} {pid}] {d['texto']}")
    s, txt = verif_prov.chamar("Você confere fatos com rigor e não inventa.",
                               "[[TAREFA:fatos]]\nCompare cada AFIRMAÇÃO FACTUAL dos turnos do debate (número, preço, data, nome, promessa, notícia) com o MATERIAL e o BOLETIM abaixo. "
                               "Opinião e sentimento NÃO são fatos. Liste só as afirmações factuais que NÃO têm base no material nem no boletim. Responda SÓ com JSON: "
                               '{"afirmacoes_sem_base":[{"quem":"Pxxx","trecho":"...","motivo":"..."}]}\n\n'
                               f"MATERIAL:\n{mat}\n\nBOLETIM:\n{boletim[:3000]}\n\nTURNOS:\n" + "\n".join(turnos)[:9000], [], 1500)
    d = _json(txt) if s == 200 else None
    if not isinstance(d, dict):
        return {"feita": True, "motivo": f"verificador falhou ({s}); só a conferência automática de números rodou", "marcadas": det, "verificador": "só números"}
    return {"feita": True, "marcadas": det + [x for x in d.get("afirmacoes_sem_base", []) if isinstance(x, dict)], "verificador": verif_prov.nome}


def ata_md(ata, regra, checagem) -> str:
    marc = {(m.get("quem"), (m.get("trecho") or "")[:40]) for m in checagem.get("marcadas", [])}
    L = ["# Ata do debate (simulação: reação de personas, nunca depoimento)", "", f"- Participantes ({len(ata['participantes'])}): regra de escolha: {regra}", ""]
    L += ["| id | nome | segmento | nota p/ a peça | desempenho | avaliou com | sala com |", "|---|---|---|---|---|---|---|"] + [f"| {p['id']} | {p['nome']} | {p['segmento']} | {p['nota']} | {p.get('desempenho')} | {p['provedor']} | {p.get('sala')} |" for p in ata["participantes"]]
    nomes = {p["id"]: p["nome"] for p in ata["participantes"]}
    if ata.get("invalido"):
        L += ["", f"> 🔴 {ata['invalido']}", ""]

    def marcar(pid, texto):
        return texto + (" **[NÃO ENCONTRADO NO MATERIAL]**" if any(q == pid and t and t in texto for q, t in ((m.get('quem'), (m.get('trecho') or '')[:40]) for m in checagem.get('marcadas', []))) else "")
    L += ["", "## Rodada 1: abertura"] + [f"- **{nomes[k]}** ({k}): {marcar(k, v['texto'])}" for k, v in ata["abertura"].items()]
    L += ["", "## Rodada 2: confronto (pares do moderador)"]
    for pr in ata["pares"]:
        L.append(f"- {nomes[pr['a']]} x {nomes[pr['b']]}" + (" (pareamento por notas: o moderador falhou)" if pr.get("fallback") else ""))
    L += [f"  - **{nomes[k]}**: {marcar(k, v['texto'])}" for k, v in ata["confronto"].items()]
    mud = [k for k, v in ata["fechamento"].items() if v.get("mudou") is True]
    L += ["", f"## Rodada 3: fechamento ({len(mud)} de {len(ata['fechamento'])} mudaram de ideia)"]
    for k, v in ata["fechamento"].items():
        L.append(f"- **{nomes[k]}**: mudou={v.get('mudou')} · nota final {v.get('nota_final')} · {v.get('motivo', '')}")
    L += ["", "## Resumo do moderador", ata["moderador_resumo"] or "(sem resumo)", "", "## Checagem de fatos"]
    if not checagem.get("feita"):
        L.append(f"- NÃO FEITA: {checagem.get('motivo')}")
    elif not checagem["marcadas"]:
        L.append(f"- Nenhuma afirmação factual sem base encontrada (verificador: {checagem.get('verificador')}).")
    else:
        L += [f"- {m.get('quem')}: \"{m.get('trecho')}\" → {m.get('motivo')}" for m in checagem["marcadas"]]
    return "\n".join(L) + "\n"


# ------------------------------------------------------------------ validações leves (por rodada)
def validacoes_rodada(modo, res, ab, cfg_v) -> dict:
    notas = [m for m in (_nota_persona(modo, r, ab) for r in res) if m is not None]
    desvio = round(statistics.pstdev(notas), 2) if len(notas) > 1 else None
    objs = [str((r["resposta"] if not ab else r["resposta"]["material_1"]).get("objecao", "")).lower() for r in res if r["ok"]]
    grupos: list[tuple[set, int]] = []
    for o in objs:
        t = set(re.findall(r"\w{4,}", o))
        for g in grupos:
            if t and len(t & g[0]) / max(1, len(t | g[0])) >= 0.5:
                grupos[grupos.index(g)] = (g[0], g[1] + 1)
                break
        else:
            grupos.append((t, 1))
    top = max((c for _, c in grupos), default=0)
    pct = round(100 * top / len(objs), 1) if objs else 0
    alertas = []
    if desvio is not None and desvio < cfg_v["desvio_minimo"]:
        alertas.append(f"painel uniforme (desvio {desvio} < {cfg_v['desvio_minimo']})")
    if pct > cfg_v["objecoes_iguais_max_pct"]:
        alertas.append(f"{pct}% das objeções são iguais (> {cfg_v['objecoes_iguais_max_pct']}%)")
    return {"desvio": desvio, "objecoes_iguais_pct": pct, "alertas": alertas}


def _clausulas_canario(modo_nome: str, texto: str) -> str:
    if modo_nome in ("pagina", "oferta"):
        return re.sub(r"R\$\s?\d+(?:[.,]\d+)*", "", texto)
    if modo_nome == "roteiro":
        partes = re.split(r"(?<=[.!?])\s+", texto.strip(), maxsplit=1)
        return partes[1] if len(partes) > 1 else texto
    if modo_nome in ("criativo", "capa", "tela-app"):
        return "\n".join(l for l in texto.splitlines() if not re.search(r"clique|compre|comprar|saiba mais|baixe|baixar|acesse|botão|botao", l, re.I))
    if modo_nome == "legenda":
        linhas = [l for l in texto.strip().splitlines() if l.strip()]
        return "\n".join(linhas[:-1]) if len(linhas) > 1 else texto
    return texto


def criar_canario(entrada: Path, modo_nome: str, destino: Path) -> tuple[Path, bool]:
    destino.mkdir(parents=True, exist_ok=True)
    mudou = False
    for f in entrada.iterdir():
        if f.suffix.lower() in (".txt", ".md", ".html", ".htm"):
            t = f.read_text(encoding="utf-8", errors="ignore")
            novo = _clausulas_canario(modo_nome, t)
            mudou = mudou or novo != t
            (destino / f.name).write_text(novo, encoding="utf-8")
        elif f.is_file():
            shutil.copy(f, destino / f.name)
    return destino, mudou


def detectou(modo_nome: str, res, ab, cfg) -> dict:
    palavras = cfg["canario"].get(modo_nome, {}).get("palavras", [])
    if not palavras:
        return {"aplicavel": False}
    ok = [r for r in res if r["ok"]]
    achou = sum(1 for r in ok if any(w in _textos(r, ab) for w in palavras))
    pct = round(100 * achou / len(ok), 1) if ok else 0
    return {"aplicavel": True, "defeito": cfg["canario"][modo_nome]["defeito"], "apontaram": achou, "de": len(ok), "pct": pct, "passou": pct >= cfg["validacao"]["canario_minimo_pct"]}
