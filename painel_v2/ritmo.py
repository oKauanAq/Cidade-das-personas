"""Ritmo e disjuntor por provedor (v2.2, 09/12). Corrige a CLASSE de falha da 1ª rodada real (56/100 personas perdidas por 429):
- cada provedor tem disjuntor: 429 seguidos abrem o circuito por um tempo crescente; cota DIÁRIA esgotada fecha o provedor na rodada;
- resposta vazia (ou "limite atingido" no texto) conta como falha, nunca como sucesso;
- sonda antes da rodada: provedor que não responde a 1 chamada mínima nem entra (inclusive o Claude: acabou o "usando mesmo assim");
- quadros/prints são DESCRITOS uma vez por um modelo com visão e a descrição vai no texto, para quem não enxerga imagem também "ver";
- NVIDIA entra em roteiro só quando a entrada declara pessoas_reais: false (animação), mantendo a regra de nunca rosto/voz real.
"""
from __future__ import annotations

import collections
import re
import time
from pathlib import Path

import painel as P

DIARIO = re.compile(r"per[ _-]?day|perday|daily|quota|RESOURCE_EXHAUSTED|free-models-per-day|requests per day", re.I)
LIMITE_TXT = re.compile(r"usage limit|limit reached|hit your (usage )?limit|rate limit|you've hit", re.I)


def envolver(pv):
    if getattr(pv, "_r", None) is not None:
        return pv
    pv._r = {"seguidos": 0, "aberto_ate": 0.0, "esgotado": False, "motivo": ""}
    pv._codigos = collections.Counter()
    orig = pv.chamar

    def chamar(sistema, usuario, imagens, max_tokens=2200):
        r = pv._r
        if r["esgotado"] or time.time() < r["aberto_ate"]:
            pv._codigos["pulado"] += 1
            return "INDISPONIVEL", r["motivo"] or "circuito aberto"
        s, txt = orig(sistema, usuario, imagens, max_tokens)
        txt = txt or ""
        if s == 200 and LIMITE_TXT.search(txt[:300]) and len(txt) < 400:
            s = 429
        if s == 200 and not txt.strip():
            s = "VAZIO"
        pv._codigos[str(s)] += 1
        with P._LOCK:
            if s == 200:
                r["seguidos"] = 0
            elif s == 429:
                r["seguidos"] += 1
                if DIARIO.search(txt or ""):
                    r["esgotado"], r["motivo"] = True, "cota diária esgotada"
                elif r["seguidos"] >= 2:
                    seg = min(60 * 2 ** (r["seguidos"] - 2), 600)
                    r["aberto_ate"], r["motivo"] = time.time() + seg, f"429 seguidos: pausa de {seg}s"
            elif s in ("VAZIO", "ERRO") and pv.nome == "claude":
                r["seguidos"] += 1
                if r["seguidos"] >= 2:
                    r["esgotado"], r["motivo"] = True, "Claude sem resposta 2x (provável limite da conta)"
        return s, txt

    def espera_sugerida():
        r = pv._r
        if r["esgotado"] or time.time() < r["aberto_ate"]:
            return None
        return 12
    pv.chamar = chamar
    pv.espera_sugerida = espera_sugerida
    return pv


def disponivel(pv) -> bool:
    r = getattr(pv, "_r", None)
    return r is None or (not r["esgotado"] and time.time() >= r["aberto_ate"])


def sondar(pv) -> tuple[bool, str]:
    envolver(pv)
    s, txt = pv.chamar("Responda exatamente com a palavra ok.", "ok?", [], 20)
    if s == 200:
        return True, "ok"
    if s == 429 and not pv._r["esgotado"]:
        pv._r["seguidos"] = 0
        return True, "429 na sonda (limite por minuto): entra, com disjuntor"
    return False, f"{s}: {str(txt)[:120]}"


def preparar(provs: list) -> tuple[list, list[str]]:
    vivos, linhas = [], []
    for pv in provs:
        ok, m = sondar(pv)
        linhas.append(f"{pv.nome} ({pv.cfg.get('modelo')}): {'✅' if ok else '❌'} {m}")
        if ok:
            vivos.append(pv)
    return vivos, linhas


def proxima_reabertura(provs: list) -> float | None:
    agora, prox = time.time(), None
    for pv in provs:
        r = getattr(pv, "_r", None)
        if r is None or (not r["esgotado"] and agora >= r["aberto_ate"]):
            return 0.0
        if not r["esgotado"]:
            d = r["aberto_ate"] - agora
            prox = d if prox is None else min(prox, d)
    return prox


def resumo_codigos(provs: list) -> str:
    partes = []
    for pv in provs:
        c = getattr(pv, "_codigos", None)
        if c:
            partes.append(f"{pv.nome}: " + ", ".join(f"{k}×{v}" for k, v in c.most_common()) + (f" [{pv._r['motivo']}]" if pv._r["motivo"] else ""))
    return " · ".join(partes)


def pessoas_reais(pasta: Path) -> bool:
    """True (seguro) a menos que a entrada declare `pessoas_reais: false` em entrada.yaml."""
    f = pasta / "entrada.yaml"
    if f.is_file():
        return not re.search(r"^\s*pessoas_reais:\s*false", f.read_text(encoding="utf-8"), re.M | re.I)
    return True


def nvidia_extra(livres: list, modo: dict, pastas: list[Path], env: dict) -> tuple[list, str]:
    if any(p.nome == "nvidia" for p in livres) or any(pessoas_reais(p) for p in pastas):
        return livres, ""
    c = P.yml(P.RAIZ / "config" / "provedores.yaml")["provedores"].get("nvidia")
    chave = env.get((c or {}).get("chave_env", ""), "")
    if not c or not chave:
        return livres, ""
    return livres + [P.Provedor("nvidia", {**c, "modos": c.get("modos", []) + [modo["nome"]]}, chave)], \
        "🟢 NVIDIA liberada neste modo: as entradas declaram pessoas_reais: false (animação, sem rosto/voz real)"


PEDIDO_DESC = ("Descreva de forma OBJETIVA o que aparece nestas imagens ({oque}). Inclua: todo texto escrito na tela (exato, entre aspas), "
               "o que ocupa o centro, cores dominantes, tamanho/legibilidade do texto, e se parece haver movimento. Máximo 120 palavras. Sem opinião, sem elogio.")


def descrever_imagens(mats: list[dict], provs: list, modo: dict) -> str:
    vis = [p for p in provs if p.cfg.get("aceita_imagem") and disponivel(p)]
    if not vis or not any(m["imagens"] for m in mats):
        return "" if not any(m["imagens"] for m in mats) else "🔴 imagens NÃO descritas: nenhum modelo com visão disponível"
    oque = "quadros dos primeiros segundos de um vídeo curto" if modo["nome"] in ("roteiro", "capa") else "telas de uma página ou criativo"
    feitas = []
    for m in mats:
        if not m["imagens"] or m.get("descricao_imagem"):
            continue
        for pv in vis:
            s, txt = pv.chamar("Você descreve imagens com precisão, em português.", PEDIDO_DESC.format(oque=oque), m["imagens"][:4], 400)
            if s == 200 and txt.strip():
                m["descricao_imagem"] = txt.strip()
                m["texto"] = f"[O QUE APARECE NA TELA · descrição das imagens]\n{txt.strip()}\n\n" + (m["texto"] or "")
                feitas.append(f"{m['nome']} por {pv.nome}")
                break
    falt = [m["nome"] for m in mats if m["imagens"] and not m.get("descricao_imagem")]
    return ("🟢 imagens descritas para todas as personas: " + "; ".join(feitas)) + (f" · 🔴 sem descrição: {', '.join(falt)}" if falt else "")
