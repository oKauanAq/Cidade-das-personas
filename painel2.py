#!/usr/bin/env python
"""Painel de Personas v2 (3 camadas, 3 fases). A v1 (painel.py) continua funcionando e é reaproveitada aqui.
Uso:
  python painel2.py --gerar-nucleos                       (P001..P100 + checagem de diversidade)
  python painel2.py --checar-diversidade
  python painel2.py --vestir exemplo-pagina                (vestimenta 60/20/10/10 do projeto)
  python painel2.py --boletim exemplo-pagina               (cria o boletim do momento a preencher; validade 7 dias)
  python painel2.py --rapida --projeto exemplo-video --modo roteiro --entrada entradas/exemplo-video-a [--entrada-b ...]    (20 personas, só grátis, sem debate)
  python painel2.py --rodada --projeto exemplo-pagina --modo pagina --entrada entradas/exemplo-pagina --n 100 --debate        (completa: Claude ~10% + debate)
  python painel2.py --validar exemplo-pagina --modo pagina --entrada entradas/exemplo-pagina                                  (canário, reteste, diversidade, calibração)
Qualquer comando aceita --simulado (provedor offline, sem rede nem chave)."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
import time
from datetime import datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
sys.path.insert(0, str(RAIZ))

import painel as P  # noqa: E402
from painel_v2 import nucleos as N  # noqa: E402
from painel_v2 import projeto as J  # noqa: E402
from painel_v2 import provedores_v2 as PV
from painel_v2 import ritmo as RT  # noqa: E402
from painel_v2 import rodada as R  # noqa: E402
from painel_v2 import desempenho as D  # noqa: E402
from painel_v2 import orcamento as OR  # noqa: E402
from painel_v2 import telas as TL  # noqa: E402


def caminho(s: str) -> Path:
    p = Path(s)
    return p if p.is_absolute() else RAIZ / p


def hash_entrada(mats) -> str:
    return hashlib.sha256(json.dumps([(m["nome"], m["texto"], [str(i) for i in m["imagens"]]) for m in mats], ensure_ascii=False).encode()).hexdigest()[:16]


def executar(a) -> dict:
    cfg = J.cfg()
    projeto = J.carregar_projeto(a.projeto)
    modo = P.yml(RAIZ / "config" / "modos" / f"{a.modo}.yaml")
    env = P.carregar_env() if not a.simulado else {}
    avisos = []
    completa = bool(a.debate) and not a.rapida
    n = a.n or (cfg["n_rapido"] if (a.rapida or not completa) else cfg["n_completo"])
    nucleos = N.carregar()
    # boletim
    est = J.estado_boletim(a.projeto)
    if not a.sem_boletim:
        if not est["ok"] and not a.simulado:
            sys.exit(est["aviso"] + "\n(use --sem-boletim para seguir sem contexto do momento)")
        if est.get("aviso"):
            avisos.append(est["aviso"])
        R.CTX["boletim"] = est.get("texto", "")
    else:
        R.CTX["boletim"] = ""
        avisos.append("🟡 rodada SEM boletim do momento (--sem-boletim)")
    personas = J.montar_personas(a.projeto, nucleos, n, a.semente)
    R.CTX["memoria"] = {p["id"]: J.memoria_ler(a.projeto, p["id"]) for p in personas} if a.com_memoria else {}
    P.prompt_sistema = R.prompt_sistema_v2                       # a avaliação da v1 passa a vestir núcleo + boletim + memória
    P.prompt_usuario = R.prompt_usuario_v2                       # e a dizer qual imagem anexa é de qual material
    mats = [P.ler_entrada(caminho(a.entrada))]
    if a.entrada_b:
        mats.append(P.ler_entrada(caminho(a.entrada_b)))
    ab = len(mats) == 2
    telas = {"fatiadas": [], "mantidas": 0}
    if modo.get("usa_imagem"):                                  # 8.3: página inteira entra por tela (1ª, meio, fim)
        telas = TL.fatiar_materiais(mats, RAIZ / "saidas" / "_telas" / f"{datetime.now():%Y%m%d-%H%M%S}")
        if telas["fatiadas"]:
            avisos.append("🟡 páginas por tela: " + "; ".join(telas["fatiadas"]))
    orc = OR.ler()
    dec = OR.decidir(bool(getattr(a, "so_gratis", False) or a.forcar_gratis) or a.simulado, orc) if not a.simulado else {"so_gratis": True, "motivo": "simulado", "uso": {}}
    uso_antes = dec["uso"]
    # provedores
    claude = None
    motivo_claude = "não usado (rodada rápida, simulada ou --forcar-gratis)"
    if a.simulado:
        livres = [PV.Simulado()]
    else:
        # sem filtrar por visão: quem aceita imagem recebe os quadros, os demais avaliam o texto (a cobertura sai no relatório: "Imagem lida por x/N")
        livres = P.montar_provedores(modo, env, a.provedores.split(",") if a.provedores else None, False)
        pastas = [caminho(a.entrada)] + ([caminho(a.entrada_b)] if a.entrada_b else [])
        livres, aviso_nv = RT.nvidia_extra(livres, modo, pastas, env)
        if aviso_nv:
            avisos.append(aviso_nv)
        livres, sonda = RT.preparar(livres)                    # v2.2: só entra quem responde à sonda
        avisos.append("🔎 sonda dos provedores: " + " · ".join(sonda))
        if not livres:
            sys.exit("nenhum provedor grátis respondeu à sonda agora: " + " · ".join(sonda))
        if completa and dec["so_gratis"]:
            motivo_claude = "só grátis: " + dec["motivo"]
            avisos.append(f"🟡 {motivo_claude}. A rodada completa segue SÓ com grátis (sala e moderador nos grátis).")
        elif completa:
            ok_c, motivo_claude = PV.claude_disponivel(cfg["claude"], completa=True)
            if ok_c:
                try:
                    claude = R._instrumentar(PV.ClaudeCLI(cfg["claude"]))
                    ok_s, m_s = RT.sondar(claude)               # v2.2: acabou o "usando mesmo assim"
                    if not ok_s:
                        claude = None
                        raise RuntimeError(f"sonda do Claude falhou ({m_s})")
                    motivo_claude += f" · {dec['motivo']}"
                except Exception as e:
                    ok_c, motivo_claude = False, f"Claude indisponível: {e}"
            if not ok_c:
                avisos.append(f"🟡 {motivo_claude}. A rodada completa segue SÓ com grátis (troca automática).")
                dec = {**dec, "so_gratis": True, "motivo": motivo_claude}
    for pv in livres:
        R._instrumentar(pv)
    if not a.simulado:
        d_img = RT.descrever_imagens(mats, livres, modo)         # v2.2: quem não enxerga imagem recebe a descrição
        if d_img:
            avisos.append(d_img)
    claude_ids = J.escolher_claude(personas, cfg["claude"], n) if claude else set()
    h = P.hash_personas(personas)
    P.log(f"v2 · {a.projeto} · modo {a.modo} · n={n} · {'COMPLETA' if completa else 'rápida'} · provedores {[p.nome for p in livres]}{' + claude (' + str(len(claude_ids)) + ' personas)' if claude else ''}")
    t0 = time.time()
    res, estat = R.fase1(personas, modo, mats, livres, claude, claude_ids, a.semente, a.workers)
    t1 = time.time() - t0
    publico = {"nome": a.projeto, "area": projeto.get("area", ""), "segmentos": [{"id": s["id"], "rotulo": s["rotulo"]} for s in J._ids_segmentos(projeto)]}
    out = {"orc": orc, "decisao_orcamento": dec, "uso_antes": uso_antes, "telas": telas, "desemp": None, "sala_info": None, "cfg": cfg, "projeto": projeto, "modo": modo, "mats": mats, "ab": ab, "personas": personas, "res": res, "estat": estat, "livres": livres, "claude": claude,
           "claude_ids": claude_ids, "completa": completa, "n": n, "h": h, "publico": publico, "avisos": avisos, "boletim": est, "t_fase1": t1, "motivo_claude": motivo_claude,
           "ata": None, "regra_debate": "", "checagem": None}
    if completa:
        sc = orc["sala"]
        res_por_id = {r["persona"]["id"]: r for r in res}
        nota = {r["persona"]["id"]: R._nota_persona(modo, r, ab) for r in res}
        # juiz de desempenho (parte subjetiva); sem juiz a nota usa só as regras objetivas
        grat = lambda nome: next((p for p in livres if p.nome == nome), livres[0])      # noqa: E731
        juiz = (claude if (claude and orc["juiz"]["preferido"] == "claude") else grat(orc["juiz"]["reserva"]))
        P.log(f"desempenho: juiz {juiz.nome}")
        juizo = D.juiz_llm(juiz, res, ab, orc["juiz"]["lote"])
        desemp = D.pontuar(res, modo, ab, mats, R.CTX["boletim"], juizo)
        out["desemp"] = desemp
        provs_nome = {p.nome: p for p in livres + ([claude] if claude else [])}
        elim = (lambda cands: D.eliminar_com_juiz(juiz, [p for p in personas if p["id"] in cands], res_por_id, ab, mats, sc["tamanho"], provs_nome))
        esc, regra, info = D.selecionar_sala(personas, res, desemp, nota, sc, eliminar=elim)
        out["sala_info"] = info
        sala_claude = claude if (claude and orc["claude"]["sala_claude"] and claude.chamadas < orc["claude"]["teto_chamadas_rodada"]) else None
        mod = sala_claude or grat(cfg["moderador"]["reserva"])
        verif = sala_claude or grat(cfg["verificador_fatos"]["reserva"])
        P.log(f"sala com {len(esc)} personas · {regra} · sala/moderador {mod.nome} · verificador {verif.nome}")
        ata = R.debate(esc, nota, res, modo, mats, livres, claude, mod, cfg, a.projeto, sala_prov=sala_claude, desemp=desemp)
        out["ata"], out["regra_debate"] = ata, regra
        out["checagem"] = R.checar_fatos(ata, mats, R.CTX["boletim"], verif)
        if claude:
            PV.registrar_uso(completa=True)
    out["tempo"] = time.time() - t0
    cods = RT.resumo_codigos(livres + ([claude] if claude else []))
    if cods:
        avisos.append("📉 respostas por provedor: " + cods)
    uso_depois = OR.uso_conta(orc["claude"]["conta"]) if (claude and not a.simulado) else {}
    out["consumo"] = OR.medidor(livres + ([claude] if claude else []), orc["claude"]["conta"], uso_antes, uso_depois)
    out["valid"] = R.validacoes_rodada(modo, res, ab, cfg["validacao"])
    return out


def salvar(out: dict, a, registrar_calibracao: bool = True) -> Path:
    modo, mats, ab, res = out["modo"], out["mats"], out["ab"], out["res"]
    provs = out["livres"] + ([out["claude"]] if out["claude"] else [])
    md, meta = P.montar_relatorio(None, modo, out["publico"], mats, res, out["personas"], provs, out["estat"], a.semente, out["h"], out["tempo"])
    topo = [f"> **Painel v2 · rodada {'COMPLETA' if out['completa'] else 'rápida'}** · projeto {a.projeto} · Claude: {out['motivo_claude']}"]
    topo += [f"> {x}" for x in out["avisos"]]
    topo += [f"> 🔴 VALIDAÇÃO: {x}" for x in out["valid"]["alertas"]]
    topo.append(f"> Diversidade das notas: desvio {out['valid']['desvio']} · objeções iguais {out['valid']['objecoes_iguais_pct']}%")
    topo.append(f"> Consumo: {out['consumo']['total_chamadas']} chamadas · ~{out['consumo']['total_tokens']} tokens · orçamento: {out['decisao_orcamento']['motivo']}")
    chk = out.get("checagem")
    if chk:
        topo.append(f"> Debate honesto: {len(chk['marcadas'])} afirmação(ões) sem base marcada(s)" if chk.get("feita") else f"> Debate honesto: NÃO CHECADO ({chk.get('motivo')})")
    md = md.replace("\n\n", "\n\n" + "\n".join(topo) + "\n\n", 1)
    (RAIZ / "saidas").mkdir(exist_ok=True)
    nome = f"{datetime.now():%Y-%m-%d} - v2 {'completa' if out['completa'] else 'rapida'} - {modo['nome']} - {a.projeto} - {' vs '.join(m['nome'] for m in mats)}"
    base = RAIZ / "saidas" / nome
    if base.with_suffix(".md").exists():
        base = RAIZ / "saidas" / f"{nome} ({datetime.now():%H%M})"
    base.with_suffix(".md").write_text(P.scrub(md), encoding="utf-8")
    custos = P.yml(RAIZ / "config" / "custos.yaml") if (RAIZ / "config" / "custos.yaml").is_file() else {}
    rastro = {"projeto": a.projeto, "modo": modo["nome"], "data": f"{datetime.now():%Y-%m-%d %H:%M}", "hash_entrada": hash_entrada(mats), "hash_personas": out["h"],
              "prompts_versao": R.versao_prompts(), "semente": a.semente, "n": out["n"], "boletim": {k: out["boletim"].get(k) for k in ("arquivo", "idade_dias", "pendentes")},
              "claude": out["motivo_claude"], "orcamento": {"so_gratis": out["decisao_orcamento"]["so_gratis"], "motivo": out["decisao_orcamento"]["motivo"], "uso_antes": out["uso_antes"]},
              "consumo": out["consumo"], "telas": out["telas"], "sala": out.get("sala_info"),
              "desempenho": {k: {x: v[x] for x in ("nota", "inventou", "citou", "json_primeira", "motivo")} for k, v in (out.get("desemp") or {}).items()},
              "tempo_s": round(out["tempo"]), "avisos": out["avisos"], "validacao": out["valid"],
              "modelo_por_persona": {r["persona"]["id"]: (r["modelo"] if r["ok"] else None) for r in res},
              "custo": {p.nome: {"modelo": p.cfg["modelo"], "chamadas": p.chamadas, "falhas": p.falhas, "segundos": round(p.seg), "tokens_estimados_in": getattr(p, "tok_in", 0),
                                 "tokens_estimados_out": getattr(p, "tok_out", 0),
                                 "usd_estimado": round((getattr(p, "tok_in", 0) * custos.get(p.nome, {}).get("usd_por_mi_in", 0) + getattr(p, "tok_out", 0) * custos.get(p.nome, {}).get("usd_por_mi_out", 0)) / 1e6, 4)}
                        for p in provs}}
    base.with_suffix(".json").write_text(P.scrub(json.dumps({"meta": meta, "rastro": rastro, "respostas": res}, ensure_ascii=False, indent=1, default=str)), encoding="utf-8")
    if out.get("ata"):
        ata_f = Path(str(base) + "-ata-debate.md")
        ata_f.write_text(P.scrub(R.ata_md(out["ata"], out["regra_debate"], out["checagem"])), encoding="utf-8")
        Path(str(base) + "-ata-debate.json").write_text(P.scrub(json.dumps({"ata": out["ata"], "checagem": out["checagem"], "regra": out["regra_debate"]}, ensure_ascii=False, indent=1, default=str)), encoding="utf-8")
        Path(str(base) + "-PARA-VARREDURA.md").write_text(P.scrub(para_varredura(out, md, ata_f, rastro)), encoding="utf-8")
    if registrar_calibracao:
        P.registrar(None, modo, out["publico"], mats, meta, provs)
        for p in out["personas"]:
            r = next(x for x in res if x["persona"]["id"] == p["id"])
            if r["ok"]:
                d = r["resposta"] if not ab else r["resposta"]["material_1"]
                J.memoria_gravar(a.projeto, p["id"], " vs ".join(m["nome"] for m in mats), R._nota_persona(modo, r, ab), str(d.get("objecao", "")))
    return base.with_suffix(".md")


def para_varredura(out, md, ata_f, rastro) -> str:
    modo, ab = out["modo"], out["ab"]
    L = ["# PARA A VARREDURA FINAL (Fase 3) · não é automática", "",
         "Quem faz: uma pessoa ou um modelo forte. Entregue: veredito, **3 mudanças por ordem de impacto**, os **argumentos que viraram opiniões** (o ouro do debate), riscos.", "",
         "## Instruções para a varredura",
         "1. Leia as avaliações abaixo (cegas), a ata do debate e as flags de validação. Nada aqui é depoimento nem previsão de venda.",
         "2. Veredito em 3 linhas: o que mudar primeiro / o que funciona / maior risco. Cite ids das personas.",
         "3. 3 mudanças por ordem de impacto (cada uma: o que mudar, por que, qual persona/argumento sustenta).",
         "4. Argumentos que mudaram opinião no fechamento (quem mudou e por qual argumento específico).",
         "5. Confira se alguma afirmação factual marcada como sem base foi usada para justificar mudança: descarte essa mudança.", "",
         "## Flags", *[f"- {x}" for x in out["avisos"]], *[f"- 🔴 {x}" for x in out["valid"]["alertas"]],
         f"- Desvio das notas {out['valid']['desvio']} · objeções iguais {out['valid']['objecoes_iguais_pct']}%",
         f"- Boletim: {out['boletim'].get('arquivo')} (idade {out['boletim'].get('idade_dias')} dias, pendentes {out['boletim'].get('pendentes')})",
         f"- Rastro: hash da entrada {rastro['hash_entrada']}, prompts {rastro['prompts_versao']}, personas {rastro['hash_personas']}", "",
         "## Consumo desta rodada (medidor)", *OR.medidor_md(out["consumo"]), "",
         "## Desempenho e sala", f"- Regra da sala: {out['regra_debate']}",
         f"- Excluídas por inventar número/preço: {', '.join(out['sala_info']['excluidas_por_invencao']) or 'nenhuma'}",
         f"- Entradas na sala por equilíbrio com desempenho abaixo do mínimo: {', '.join(out['sala_info']['marcadas_fracas']) or 'nenhuma'}", "",
         "## Relatório da Fase 1 (médias, objeções, frases)", md, "", "## Avaliações individuais (compactas)",
         "| id | segmento | estilo | modelo | nota | desempenho | objeção | frase que prendeu |", "|---|---|---|---|---|---|---|---|"]
    for r in out["res"]:
        p = r["persona"]
        if not r["ok"]:
            L.append(f"| {p['id']} | {p['segmento']} | — | FALHOU | — | 0 | {','.join(r['erros'])[:80]} | |")
            continue
        d = r["resposta"] if not ab else r["resposta"]["material_1"]
        dp = (out.get("desemp") or {}).get(p["id"], {})
        L.append(f"| {p['id']} | {p['segmento']} | {p['nucleo']['estilo_decisao']} | {r['modelo']} | {round(R._nota_persona(modo, r, ab) or 0, 1)} | {dp.get('nota')}{' ⚠' + ','.join(dp['inventou']) if dp.get('inventou') else ''} | {str(d.get('objecao', ''))[:110]} | {str(d.get('frase_que_prendeu', ''))[:80]} |")
    L += ["", f"## Ata do debate (arquivo: {ata_f.name})", ata_f.read_text(encoding="utf-8")]
    return "\n".join(L) + "\n"


def validar(a) -> Path:
    cfg = J.cfg()
    a.rapida, a.debate = True, False
    linhas, md = [], [f"# Validação do painel v2 · {a.projeto} · modo {a.modo} · {datetime.now():%Y-%m-%d %H:%M}", ""]
    o1 = executar(a)
    o2 = executar(a)
    n1 = [P.resumo_material(o1["modo"], g)["nota_painel"] for g in P.por_material(o1["modo"], o1["res"], o1["ab"])]
    n2 = [P.resumo_material(o2["modo"], g)["nota_painel"] for g in P.por_material(o2["modo"], o2["res"], o2["ab"])]
    dif = max(abs(x - y) for x, y in zip(n1, n2) if x is not None and y is not None) if all(v is not None for v in n1 + n2) else None
    inverteu = o1["ab"] and len(n1) == 2 and (n1[0] - n1[1]) * (n2[0] - n2[1]) < 0
    ok_re = dif is not None and dif <= cfg["validacao"]["reteste_diferenca_max"] and not inverteu
    md += ["## Teste-reteste", f"- notas rodada 1 {n1} · rodada 2 {n2} · diferença máxima {dif} (limite {cfg['validacao']['reteste_diferenca_max']}) · ordem A/B invertida: {inverteu}", f"- **{'PASSOU' if ok_re else 'FALHOU'}**", ""]
    linhas.append(("reteste", "passou" if ok_re else "falhou", f"dif={dif}; inverteu={inverteu}"))
    # canário
    ent = caminho(a.entrada)
    dest, mudou = R.criar_canario(ent, a.modo, RAIZ / "saidas" / "_canario" / f"{ent.name}-{datetime.now():%H%M%S}")
    md.append("## Canário (defeito plantado)")
    if not mudou:
        md += ["- INCONCLUSIVO: o defeito não se aplica a esta entrada (nada mudou no texto); em imagens o canário não altera o arquivo.", ""]
        linhas.append(("canario", "inconclusivo", "defeito não aplicável"))
    else:
        a2 = argparse.Namespace(**vars(a))
        a2.entrada, a2.entrada_b = str(dest), None
        oc = executar(a2)
        d = R.detectou(a.modo, oc["res"], oc["ab"], cfg)
        md += [f"- Defeito: {d.get('defeito')} · {d.get('apontaram')} de {d.get('de')} personas apontaram ({d.get('pct')}%; mínimo {cfg['validacao']['canario_minimo_pct']}%)",
               f"- **{'PASSOU' if d.get('passou') else 'FALHOU: RODADA INVÁLIDA, o painel não enxergou o defeito'}**", ""]
        linhas.append(("canario", "passou" if d.get("passou") else "falhou", f"{d.get('pct')}%"))
    md += ["## Diversidade", f"- desvio das notas {o1['valid']['desvio']} · objeções iguais {o1['valid']['objecoes_iguais_pct']}% · alertas: {o1['valid']['alertas'] or 'nenhum'}"]
    linhas.append(("diversidade", "alerta" if o1["valid"]["alertas"] else "passou", str(o1["valid"]["alertas"])))
    nuc = N.carregar()
    sims = N.similaridades(nuc)
    lim = cfg["nucleos"]["limite_similaridade"]
    md += [f"- núcleos: par mais parecido {sims[0][0]:.2f} (limite {lim}): {'OK' if sims[0][0] <= lim else 'ACIMA'}", "", "## Calibração com o real"]
    linhas.append(("diversidade_nucleos", "passou" if sims[0][0] <= lim else "falhou", f"{sims[0][0]:.2f}"))
    try:
        P.relatorio_areas()
        md.append("- ver resultados/relatorio_areas.md (área só vira 'confiável' com ≥5 comparações e ≥70% de acerto)")
    except SystemExit:
        md.append("- sem registro com métrica real ainda: nenhuma área é 'confiável'.")
    f = RAIZ / "resultados" / "validacoes.csv"
    novo = not f.is_file()
    with open(f, "a", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        if novo:
            w.writerow(["data", "projeto", "modo", "teste", "resultado", "detalhe"])
        for t, r, d in linhas:
            w.writerow([f"{datetime.now():%Y-%m-%d %H:%M}", a.projeto, a.modo, t, r, d])
    saida = RAIZ / "saidas" / f"{datetime.now():%Y-%m-%d} - validacao - {a.modo} - {a.projeto} ({datetime.now():%H%M}).md"
    saida.write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\n".join(md))
    return saida


def main():
    ap = argparse.ArgumentParser(description="Painel de Personas v2")
    ap.add_argument("--gerar-nucleos", action="store_true")
    ap.add_argument("--checar-diversidade", action="store_true")
    ap.add_argument("--vestir")
    ap.add_argument("--boletim")
    ap.add_argument("--rodada", action="store_true", help="completa: Claude ~10%% + debate (se --debate)")
    ap.add_argument("--rapida", action="store_true")
    ap.add_argument("--validar")
    ap.add_argument("--projeto")
    ap.add_argument("--modo")
    ap.add_argument("--entrada")
    ap.add_argument("--entrada-b")
    ap.add_argument("--n", type=int, default=0)
    ap.add_argument("--semente", type=int, default=42)
    ap.add_argument("--debate", action="store_true")
    ap.add_argument("--simulado", action="store_true")
    ap.add_argument("--forcar-gratis", action="store_true")
    ap.add_argument("--so-gratis", action="store_true", help="nenhuma chamada ao Claude (fase 1, sala, moderador, juiz e verificador nos grátis)")
    ap.add_argument("--com-memoria", action="store_true")
    ap.add_argument("--sem-boletim", action="store_true")
    ap.add_argument("--sem-registro", action="store_true")
    ap.add_argument("--provedores")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--varredura-automatica", action="store_true", help="esqueleto: a varredura é manual (conta1); desativado")
    a = ap.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    cfg = J.cfg()
    if a.varredura_automatica:
        print("varredura automática: DESATIVADA (a varredura final é feita por uma pessoa ou modelo forte; use o arquivo -PARA-VARREDURA.md).")
    if a.gerar_nucleos:
        c = cfg["nucleos"]
        nuc, sims = N.gerar_validado(c["quantidade"], c["semente"], c["limite_similaridade"], c["max_tentativas"])
        f = N.salvar(nuc, sims, c["limite_similaridade"])
        print(f"{len(nuc)} núcleos gravados em biblioteca/nucleos/ · par mais parecido {sims[0][0]:.2f} (limite {c['limite_similaridade']}) · relatório {f}")
        return
    if a.checar_diversidade:
        nuc = N.carregar()
        sims = N.similaridades(nuc)
        lim = cfg["nucleos"]["limite_similaridade"]
        f = N.relatorio_diversidade(nuc, sims, lim)
        print(f"{len(nuc)} núcleos · par mais parecido {sims[0][1]} x {sims[0][2]} = {sims[0][0]:.2f} (limite {lim}) · {'OK' if sims[0][0] <= lim else 'ACIMA DO LIMITE'} · {f}")
        sys.exit(0 if sims[0][0] <= lim else 1)
    if a.vestir:
        print("vestimenta:", J.vestir(a.vestir, N.carregar(), a.semente))
        return
    if a.boletim:
        f = J.criar_boletim(a.boletim)
        print("boletim:", f, "\n", J.estado_boletim(a.boletim)["aviso"] or "ok")
        return
    if a.validar:
        a.projeto = a.validar
        if not (a.modo and a.entrada):
            ap.error("--validar exige --modo e --entrada")
        validar(a)
        return
    if a.rodada or a.rapida:
        if not (a.projeto and a.modo and a.entrada):
            ap.error("--projeto, --modo e --entrada são obrigatórios")
        out = executar(a)
        f = salvar(out, a, registrar_calibracao=not a.sem_registro)
        print(f"relatório: {f}")
        print("\n".join(out["avisos"]))
        return
    ap.print_help()


if __name__ == "__main__":
    main()
