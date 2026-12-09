"""Orçamento e medidor de consumo (ERS-v2 8.2). Lê config/orcamento.yaml, decide se a rodada pode usar Claude e mede chamadas/tokens por provedor e por conta."""
from __future__ import annotations

import sys
import os
from pathlib import Path

import painel as P

RAIZ = Path(__file__).resolve().parent.parent
PONTE = Path(os.environ.get("CIDADE_PONTE_CLAUDE", "__sem_ponte__"))  # opcional: pasta da sua ponte para o Claude Code


def ler() -> dict:
    return P.yml(RAIZ / "config" / "orcamento.yaml")


def uso_conta(conta: str) -> dict:
    """% usado da sessão e da semana da conta (leitura da ponte). None quando não há leitura confiável."""
    try:
        sys.path.insert(0, str(PONTE))
        import agentes
        e = agentes.uso_real_conta(conta)
        return {"sessao": (e.get("sessao") or {}).get("pct") if (e.get("sessao") or {}).get("confiavel") else None,
                "semana": (e.get("semana") or {}).get("pct") if (e.get("semana") or {}).get("confiavel") else None}
    except Exception as ex:
        return {"sessao": None, "semana": None, "erro": type(ex).__name__}


def decidir(so_gratis_flag: bool, orc: dict, leitor=uso_conta) -> dict:
    """Devolve {so_gratis, motivo, uso}. Troca automática: conta acima do limite da semana (ou da sessão) => só grátis."""
    c = orc["claude"]
    uso = leitor(c["conta"])
    if so_gratis_flag:
        return {"so_gratis": True, "motivo": "--so-gratis", "uso": uso}
    if c.get("so_gratis"):
        return {"so_gratis": True, "motivo": "config/orcamento.yaml: so_gratis=true", "uso": uso}
    sem, ses = uso.get("semana"), uso.get("sessao")
    if sem is not None and sem > c["limite_semana_pct"]:
        return {"so_gratis": True, "motivo": f"TROCA AUTOMÁTICA: {c['conta']} em {sem:.0f}% da semana (> {c['limite_semana_pct']}%)", "uso": uso}
    if ses is not None and ses > c["limite_sessao_pct"]:
        return {"so_gratis": True, "motivo": f"TROCA AUTOMÁTICA: {c['conta']} em {ses:.0f}% da sessão de 5 h (> {c['limite_sessao_pct']}%)", "uso": uso}
    desc = "leitura de cota indisponível (segue com Claude)" if sem is None and ses is None else f"{c['conta']}: semana {sem}% · sessão {ses}%"
    return {"so_gratis": False, "motivo": desc, "uso": uso}


def medidor(provs: list, conta: str, uso_antes: dict, uso_depois: dict | None = None) -> dict:
    """Tabela de consumo por provedor (chamadas, falhas, tokens estimados) e por conta (só o Claude)."""
    por_prov = {}
    for p in provs:
        por_prov[p.nome] = {"modelo": p.cfg.get("modelo"), "chamadas": p.chamadas, "falhas": p.falhas, "segundos": round(p.seg),
                            "tokens_in": getattr(p, "tok_in", 0), "tokens_out": getattr(p, "tok_out", 0)}
    por_conta = {}
    claude = next((p for p in provs if p.nome == "claude"), None)
    if claude:
        por_conta[conta] = {"chamadas": claude.chamadas, "tokens_in": getattr(claude, "tok_in", 0), "tokens_out": getattr(claude, "tok_out", 0),
                            "semana_antes": uso_antes.get("semana"), "semana_depois": (uso_depois or {}).get("semana"),
                            "sessao_antes": uso_antes.get("sessao"), "sessao_depois": (uso_depois or {}).get("sessao")}
    return {"por_provedor": por_prov, "por_conta": por_conta,
            "total_chamadas": sum(v["chamadas"] for v in por_prov.values()),
            "total_tokens": sum(v["tokens_in"] + v["tokens_out"] for v in por_prov.values())}


def medidor_md(m: dict) -> list[str]:
    L = ["| provedor | modelo | chamadas | falhas | tokens in | tokens out |", "|---|---|---|---|---|---|"]
    L += [f"| {k} | {v['modelo']} | {v['chamadas']} | {v['falhas']} | {v['tokens_in']} | {v['tokens_out']} |" for k, v in m["por_provedor"].items()]
    for conta, v in m["por_conta"].items():
        L.append(f"\nConta {conta} (Claude): {v['chamadas']} chamadas · semana {v['semana_antes']}% → {v['semana_depois']}% · sessão {v['sessao_antes']}% → {v['sessao_depois']}%")
    L.append(f"\nTotal: {m['total_chamadas']} chamadas · ~{m['total_tokens']} tokens (estimados: caracteres/4).")
    return L
