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


def pontuar(res: list[dict], modo: dict, ab: bool, mats: list[dict], boletim: str, juizo: dict | None = None) -> dict:
    """Versão aberta: só a regra de honestidade (quem cita número que não está no material ou no boletim fica fora da mesa).
    A nota de desempenho completa (citação, especificidade, coerência com a personalidade, juiz por modelo) está na versão completa."""
    base = " ".join((m.get("texto") or "") for m in mats) + " " + (boletim or "")
    out = {}
    for r in res:
        pid = r["persona"]["id"]
        if not r["ok"]:
            out[pid] = {"nota": None, "inventou": [], "citou": None, "json_primeira": None, "motivo": "sem resposta válida"}
            continue
        sem = numeros_sem_base(textos_da_resposta(r, ab), base)
        out[pid] = {"nota": 0.0 if sem else 7.0, "inventou": sem, "citou": None, "json_primeira": None,
                    "motivo": ("inventou: " + ", ".join(sem)) if sem else "regra aberta: sem invenção de números"}
    return out


def juiz_llm(prov, res: list[dict], ab: bool, lote: int = 10) -> dict:
    """Versão aberta: sem juiz por modelo (disponível na versão completa). O desempenho usa só as regras objetivas."""
    return {}

def selecionar_sala(personas: list[dict], res: list[dict], desemp: dict, nota_peca: dict, sala_cfg: dict, eliminar=None) -> tuple[list[dict], str, dict]:
    """Versão aberta: mesa simples e equilibrada (metade quem gostou mais, metade quem gostou menos, céticos garantidos),
    excluindo quem inventou número. Seleção por desempenho e rodada eliminatória: versão completa."""
    tam = sala_cfg.get("tamanho", 12)
    ok = [p for p in personas if nota_peca.get(p["id"]) is not None and not (desemp.get(p["id"]) or {}).get("inventou")]
    ok.sort(key=lambda p: nota_peca[p["id"]])
    cet = [p for p in ok if p["segmento"] == "cetico"][:2]
    resto = [p for p in ok if p not in cet]
    metade = (tam - len(cet)) // 2
    esc = cet + resto[:metade] + resto[::-1][:tam - len(cet) - metade]
    vistos, final = set(), []
    for p in esc:
        if p["id"] not in vistos:
            vistos.add(p["id"]); final.append(p)
    info = {"validas": len(ok), "candidatas": len(ok), "eliminatoria": False, "marcadas_fracas": [],
            "excluidas_por_invencao": [p["id"] for p in personas if (desemp.get(p["id"]) or {}).get("inventou")], "equilibrio": {}}
    return final[:tam], f"mesa aberta: {len(final[:tam])} personas (quem gostou mais e menos, {len(cet)} céticos)", info


def eliminar_com_juiz(prov, cands_pers: list[dict], res_por_id: dict, ab: bool, mats: list[dict], alvo: int, provs_por_nome: dict):
    """Versão aberta: a rodada eliminatória com juiz está na versão completa. Aqui fica com as primeiras por desempenho."""
    return [p["id"] for p in cands_pers[:alvo]]
