"""Desempenho por persona (ERS-v2 8.1/8.3) e seleção da sala. "Desempenho" = QUALIDADE da avaliação, não nota alta para a peça.
Nota 0-10 = JSON de primeira (1) + citou trecho real (3) + objeção específica (2) + coerente com a personalidade (2) + nada inventado (2).
Inventou número/preço que não existe no material, no boletim nem na própria vestimenta => desempenho 0 e fora da sala."""
from __future__ import annotations

import difflib
import re
import statistics
import unicodedata

import painel as P

NUM = re.compile(r"(R\$\s?)?(\d+(?:[.,]\d+)*)")


def norm(s: str) -> str:
    s = unicodedata.normalize("NFD", str(s).lower())
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def _num_chave(x: str) -> str:
    return re.sub(r"[.,]", "", x).lstrip("0") or "0"


def numeros_citados(texto: str) -> list[tuple[str, bool]]:
    """Números relevantes de um texto: (chave, é_preço). Ignora números pequenos soltos (<= 10) que não sejam preço."""
    out = []
    for m in NUM.finditer(texto):
        chave, preco = _num_chave(m.group(2)), bool(m.group(1))
        if preco or (chave.isdigit() and int(chave) > 10):
            out.append((chave, preco))
    return out


def numeros_sem_base(texto: str, base: str) -> list[str]:
    """Números citados em `texto` que NÃO aparecem em `base` (material + boletim + vestimenta). Conferência obrigatória (8.3)."""
    ok = {_num_chave(m.group(2)) for m in NUM.finditer(base)}
    return sorted({("R$ " if preco else "") + c for c, preco in numeros_citados(texto) if c not in ok})


def textos_da_resposta(r: dict, ab: bool) -> str:
    if not r.get("ok"):
        return ""
    blocos = [r["resposta"][f"material_{i + 1}"] for i in range(2)] if ab else [r["resposta"]]
    extra = [str(r["resposta"].get("preferiu_motivo", ""))] if ab else []
    return " ".join([str(v) for b in blocos for v in b.values() if isinstance(v, str)] + extra)


def _citou(r: dict, ab: bool, material_norm: str) -> bool:
    blocos = [r["resposta"][f"material_{i + 1}"] for i in range(2)] if ab else [r["resposta"]]
    for b in blocos:
        frases = [str(b.get(k, "")) for k in ("frase_que_prendeu", "parou_em", "confusao") if isinstance(b.get(k), str)]
        frases += re.findall(r"[\"“'‘]([^\"”'’]{12,})[\"”'’]", " ".join(str(v) for v in b.values() if isinstance(v, str)))
        for f in frases:
            n = norm(f)
            if len(n) < 12:
                continue
            if n in material_norm:
                return True
            m = difflib.SequenceMatcher(None, material_norm, n, autojunk=False).find_longest_match(0, len(material_norm), 0, len(n))
            if m.size >= min(25, int(0.6 * len(n))):
                return True
    return False


def _especifica_heur(r: dict, ab: bool, material_norm: str, objs_norm: list[str]) -> float:
    """Sem juiz LLM: específica = usa >= 2 palavras do material e não é igual a muitas outras objeções."""
    b = r["resposta"]["material_1"] if ab else r["resposta"]
    o = norm(b.get("objecao", ""))
    palavras = {w for w in o.split() if len(w) >= 5}
    no_material = sum(1 for w in palavras if w in material_norm)
    repetida = sum(1 for x in objs_norm if x and x == o)
    return 2.0 if (no_material >= 2 and repetida <= 2) else (1.0 if no_material >= 1 else 0.0)


def pontuar(res: list[dict], modo: dict, ab: bool, mats: list[dict], boletim: str, juizo: dict | None = None) -> dict:
    """Pontua TODAS as respostas. `juizo` = {id: {"coerente": 0-2, "especifica": 0-2}} vindo do juiz LLM (opcional)."""
    material = "\n".join(m["texto"] or "" for m in mats)
    material_norm = norm(material)
    base_num = material + "\n" + (boletim or "")
    objs_norm = [norm((r["resposta"]["material_1"] if ab else r["resposta"]).get("objecao", "")) for r in res if r["ok"]]
    out = {}
    for r in res:
        pid = r["persona"]["id"]
        if not r["ok"]:
            out[pid] = {"nota": 0.0, "motivo": "resposta inválida (falhou em todos os provedores)", "citou": False, "inventou": [], "json_primeira": False}
            continue
        p = r["persona"]
        proprio = " ".join(str(v) for v in p.values() if isinstance(v, (str, int)))   # idade, ocupação etc. da própria vestimenta não contam como invenção
        inv = numeros_sem_base(textos_da_resposta(r, ab), base_num + "\n" + proprio) if material.strip() else []
        json1 = not any("formato" in e for e in r.get("erros", []))
        cit = _citou(r, ab, material_norm) if material_norm else False
        j = (juizo or {}).get(pid)
        esp = float(j["especifica"]) if j and "especifica" in j else _especifica_heur(r, ab, material_norm, objs_norm)
        coe = float(j["coerente"]) if j and "coerente" in j else 1.0
        nota = (1.0 if json1 else 0.0) + (3.0 if cit else 0.0) + min(2.0, esp) + min(2.0, coe) + 2.0
        motivo = []
        if inv:
            nota = 0.0
            motivo.append("INVENTOU número/preço fora do material: " + ", ".join(inv))
        if not cit:
            motivo.append("não citou trecho real")
        if not json1:
            motivo.append("JSON não veio de primeira")
        out[pid] = {"nota": round(min(10.0, nota), 1), "citou": cit, "inventou": inv, "json_primeira": json1, "especifica": esp, "coerente": coe,
                    "julgada_por_llm": bool(j), "motivo": "; ".join(motivo)}
    return out


def juiz_llm(prov, res: list[dict], ab: bool, lote: int = 10) -> dict:
    """Versão aberta: sem juiz por modelo (disponível na versão completa). O desempenho usa só as regras objetivas."""
    return {}

def _lado(nota_peca: dict, ok_ids: list[str]) -> dict:
    """a favor = metade de cima das notas PARA A PEÇA (acima da mediana), contra = o resto."""
    med = statistics.median([nota_peca[i] for i in ok_ids]) if ok_ids else 5
    return {i: ("favor" if nota_peca[i] > med else "contra") for i in ok_ids}


def selecionar_sala(personas: list[dict], res: list[dict], desemp: dict, nota_peca: dict, sala_cfg: dict, eliminar=None) -> tuple[list[dict], str, dict]:
    """Devolve (escolhidas, regra em texto, info). `eliminar(cands)` -> lista de ids (juiz) usada só quando há mais candidatas que o limite."""
    tam = sala_cfg["tamanho"]
    por_id = {p["id"]: p for p in personas}
    validas = [p["id"] for p in personas if nota_peca.get(p["id"]) is not None and not desemp[p["id"]]["inventou"]]
    lado = _lado(nota_peca, validas)
    cands = sorted([i for i in validas if desemp[i]["nota"] >= sala_cfg["desempenho_minimo"]], key=lambda i: -desemp[i]["nota"])
    info = {"validas": len(validas), "candidatas": len(cands), "eliminatoria": False, "marcadas_fracas": [], "excluidas_por_invencao": [p["id"] for p in personas if desemp[p["id"]]["inventou"]]}
    regra = [f"{len(cands)} candidatas com desempenho >= {sala_cfg['desempenho_minimo']} (de {len(validas)} avaliações válidas)"]
    pool = cands
    if len(cands) > sala_cfg["max_candidatas_sem_eliminatoria"]:
        info["eliminatoria"] = True
        ids = eliminar(cands) if eliminar else None
        ids = [i for i in (ids or []) if i in cands]
        pool = (ids + [i for i in cands if i not in ids])[:max(tam, len(ids))] if ids else cands[:tam + 8]
        regra.append(f"rodada ELIMINATÓRIA (> {sala_cfg['max_candidatas_sem_eliminatoria']} candidatas): juiz {'escolheu' if ids else 'FALHOU, usei os melhores por desempenho'} {len(pool)}")
    # preenche por desempenho, depois garante o equilíbrio (qualquer lado faltante entra com a melhor daquele lado, mesmo abaixo do mínimo: marcada)
    esc = pool[:tam]

    def conta():
        return (sum(1 for i in esc if lado[i] == "favor"), sum(1 for i in esc if lado[i] == "contra"), sum(1 for i in esc if por_id[i]["segmento"] == "cetico"))

    def precisa(lado_ou_cet, k):
        def tem(i):
            return (por_id[i]["segmento"] == "cetico") if lado_ou_cet == "cetico" else lado[i] == lado_ou_cet
        while sum(1 for i in esc if tem(i)) < k:
            dentro = [i for i in pool if i not in esc and tem(i)]
            fora = sorted([i for i in validas if i not in esc and tem(i)], key=lambda i: -desemp[i]["nota"])
            novo = (dentro or fora or [None])[0]
            if novo is None:
                regra.append(f"AVISO: não há {k} de '{lado_ou_cet}' entre as válidas")
                return
            if novo not in pool:
                info["marcadas_fracas"].append(novo)
            # tira o de menor desempenho que não seja necessário para outro quota
            removiveis = [i for i in sorted(esc, key=lambda i: desemp[i]["nota"]) if not tem(i)]
            if len(esc) >= tam:
                if not removiveis:
                    return
                esc.remove(removiveis[0])
            esc.append(novo)
    precisa("favor", sala_cfg["min_a_favor"])
    precisa("contra", sala_cfg["min_contra"])
    precisa("cetico", sala_cfg["min_ceticos"])
    f, c, cet = conta()
    regra.append(f"sala de {len(esc)}: {f} a favor · {c} contra · {cet} céticos" + (f" · {len(info['marcadas_fracas'])} entrada(s) por equilíbrio com desempenho abaixo do mínimo (marcadas)" if info["marcadas_fracas"] else ""))
    info["equilibrio"] = {"favor": f, "contra": c, "ceticos": cet}
    return [por_id[i] for i in esc], "; ".join(regra), info


def eliminar_com_juiz(prov, cands_pers: list[dict], res_por_id: dict, ab: bool, mats: list[dict], alvo: int, provs_por_nome: dict):
    """Versão aberta: a rodada eliminatória com juiz está na versão completa. Aqui fica com as primeiras por desempenho."""
    return [p["id"] for p in cands_pers[:alvo]]
