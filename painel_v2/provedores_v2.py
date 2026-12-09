"""Provedores extras da v2: `simulado` (testes offline, determinístico) e `claude_cli` (Claude Code pela assinatura, sem API paga)."""
from __future__ import annotations

import hashlib
import json
import os
import random
import re
import subprocess
import sys
import tempfile
import time
from datetime import date
from pathlib import Path

import painel as P

RAIZ = Path(__file__).resolve().parent.parent
PONTE = Path(os.environ.get("CIDADE_PONTE_CLAUDE", "__sem_ponte__"))  # opcional: pasta da sua ponte para o Claude Code
USO = RAIZ / "resultados" / "claude_uso.json"
TAG = re.compile(r"^\[\[TAREFA:(\w+)\]\]")


class Simulado(P.Provedor):
    """Devolve JSON válido da rubrica do modo. Só 'enxerga' um defeito: preço ausente em modos pagina/oferta (serve ao teste do canário)."""

    def __init__(self, nome: str = "simulado"):
        super().__init__(nome, {"modelo": "simulado-1", "aceita_imagem": True, "rpm": 100000, "modos": []}, "sem-chave")
        self.intervalo = 0.0

    def chamar(self, sistema: str, usuario: str, imagens, max_tokens: int = 2200):
        with P._LOCK:
            self.chamadas += 1
        rng = random.Random(hashlib.sha256((sistema + usuario).encode()).hexdigest())
        tag = TAG.match(usuario)
        if tag:
            t = tag.group(1)
            if t == "pares":
                return 200, "{}"
            if t == "fechamento":
                return 200, json.dumps({"mudou": rng.random() < 0.3, "motivo": "(simulado) o argumento do colega sobre o material me convenceu em parte.", "nota_final": rng.randint(3, 9)}, ensure_ascii=False)
            if t == "juiz":
                ids = re.findall(r"^(P\d{3}) \|", usuario, re.M)
                return 200, json.dumps({"notas": [{"id": i, "coerente": 2, "especifica": rng.randint(1, 2)} for i in ids]})
            if t == "defesa":
                return 200, "(simulado) Defendo minha posição. Segundo o material, é assim. Fim."
            if t == "elimina":
                ids = re.findall(r"^(P\d{3}):", usuario, re.M)
                return 200, json.dumps({"escolhidas": ids[:12]})
            if t == "fatos":
                return 200, json.dumps({"afirmacoes_sem_base": []})
            return 200, "(simulado) Segundo o material, tenho esta posição, no meu jeito de falar."
        if "Responda APENAS com um JSON" not in usuario and "Responda APENAS com um JSON" not in sistema:
            return 200, "(texto simulado)"
        ab = "material_1" in usuario
        campos = [(m.group(1), m.group(2)) for m in re.finditer(r'^\s*"(\w+)":\s*(.+?)\s{2}//', usuario, re.M) if m.group(1) not in ("preferiu", "preferiu_motivo")]
        vistos, uniq = set(), []
        for c in campos:
            if c[0] not in vistos:
                vistos.add(c[0])
                uniq.append(c)
        sem_preco = "R$" not in usuario and re.search(r"preço|oferta|pagina|página|compr", usuario, re.I) is not None
        duvida = (re.search(r"Dúvida que costuma ter: (.+?)\. Uso", sistema) or [None, "não confio"])[1]
        material = usuario.split("--- Material", 1)[-1]
        primeira = re.split(r"(?<=[.!?])\s", material.split("---", 1)[-1].strip())[0][:120]

        def bloco():
            d = {}
            for nome, tipo in uniq:
                if "inteiro" in tipo:
                    d[nome] = rng.randint(3, 9)
                elif "true" in tipo:
                    d[nome] = rng.random() < 0.5
                elif nome == "objecao":
                    d[nome] = "Não achei o preço em lugar nenhum: quanto custa?" if (sem_preco and rng.random() < 0.85) else duvida
                elif nome == "frase_que_prendeu":
                    d[nome] = primeira
                elif nome == "parou_em":
                    d[nome] = "assisti até o fim"
                elif nome == "confusao":
                    d[nome] = "" if rng.random() < 0.6 else "não entendi a parte do meio"
                else:
                    d[nome] = "(simulado) " + primeira[:60]
            return d
        out = {"material_1": bloco(), "material_2": bloco(), "preferiu": rng.choice(["1", "2", "empate"]), "preferiu_motivo": "(simulado)"} if ab else bloco()
        return 200, json.dumps(out, ensure_ascii=False)


# ------------------------------------------------------------------ Claude pela assinatura
def _hoje() -> dict:
    d = json.loads(USO.read_text(encoding="utf-8")) if USO.is_file() else {}
    if d.get("data") != f"{date.today():%Y-%m-%d}":
        d = {"data": f"{date.today():%Y-%m-%d}", "completas": 0, "chamadas": 0}
    return d


def registrar_uso(completa: bool = False, chamadas: int = 0) -> None:
    d = _hoje()
    d["completas"] += int(completa)
    d["chamadas"] += chamadas
    USO.parent.mkdir(exist_ok=True)
    USO.write_text(json.dumps(d), encoding="utf-8")


def claude_disponivel(c: dict, completa: bool = True) -> tuple[bool, str]:
    """Teto de rodadas completas por dia + cota mínima (lida da ponte; se não souber ler, permite e avisa)."""
    if not c.get("ativo", True):
        return False, "Claude desativado em config/v2.yaml"
    if not PONTE.is_dir():
        return False, "ponte do Claude não configurada (CIDADE_PONTE_CLAUDE): provedor Claude desligado"
    if completa and _hoje()["completas"] >= c["teto_rodadas_completas_dia"]:
        return False, f"teto de {c['teto_rodadas_completas_dia']} rodadas completas/dia no Claude já usado: caindo para os grátis"
    try:
        sys.path.insert(0, str(PONTE))
        import agentes
        e = agentes.uso_real_conta(c["conta"])
        js = [j for j in (e.get("sessao"), e.get("semana")) if j and j.get("confiavel")]
        if js:
            livre = 100 - max((j.get("pct") or 0) for j in js)
            if livre < c["cota_minima_pct"]:
                return False, f"cota da {c['conta']} em {livre:.0f}% livre (< {c['cota_minima_pct']}%): caindo para os grátis"
            return True, f"cota da {c['conta']}: {livre:.0f}% livre"
    except Exception as ex:
        return True, f"cota não lida ({type(ex).__name__}): a SONDA decide"
    return True, "cota não lida: a SONDA decide"


class ClaudeCLI(P.Provedor):
    PROIBIDAS = "Bash,Read,Edit,Write,Glob,Grep,WebFetch,WebSearch,Task,NotebookEdit,TodoWrite"

    def __init__(self, c: dict):
        super().__init__("claude", {"modelo": f"claude-{c['modelo']}", "aceita_imagem": False, "rpm": 20, "modos": []}, "assinatura")
        self.c = c
        self.alias = c["modelo"]
        self.cwd = Path(tempfile.gettempdir()) / "painel-personas-claude"
        self.cwd.mkdir(exist_ok=True)
        sys.path.insert(0, str(PONTE))
        import programador
        self.exe = programador.claude_exe()
        self.token = ""
        try:
            import motor_cc
            ts = motor_cc._tokens()
            ach = [t for n, t in ts if n == c["conta"]]
            self.token = (ach or [t for _, t in ts] or [""])[0]
        except Exception:
            pass
        if not self.exe:
            raise RuntimeError("Claude Code não encontrado")

    def chamar(self, sistema: str, usuario: str, imagens, max_tokens: int = 2200):
        self.esperar()
        env = {k: v for k, v in os.environ.items() if k not in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN")}
        if self.token:
            env["CLAUDE_CODE_OAUTH_TOKEN"] = self.token
        cmd = [self.exe, "-p", "--model", self.alias, "--output-format", "json", "--max-turns", "1", "--disallowedTools", self.PROIBIDAS]
        entrada = f"{sistema}\n\n{usuario}"
        t0 = time.time()
        try:
            kw = {}
            try:
                sys.path.insert(0, str(PONTE))
                import agentes
                kw = {k: v for k, v in agentes.invisivel().items() if k not in ("stdin", "env")}
            except Exception:
                pass
            r = subprocess.run(cmd, input=entrada.encode("utf-8"), capture_output=True, timeout=self.c["timeout_s"], cwd=str(self.cwd), env=env, **kw)
            bruto = (r.stdout or b"").decode("utf-8", "ignore")
            if r.returncode != 0:
                return "ERRO", P.scrub((r.stderr or b"").decode("utf-8", "ignore")[:300] or bruto[:300])
            try:
                d = json.loads(bruto)
                txt = d.get("result") or ""
                if d.get("is_error"):
                    return "ERRO", P.scrub(str(txt)[:300])
            except ValueError:
                txt = bruto
            return 200, txt
        except subprocess.TimeoutExpired:
            return "ERRO", "timeout do Claude Code"
        except Exception as e:
            return "ERRO", P.scrub(f"{type(e).__name__}: {e}")[:300]
        finally:
            with P._LOCK:
                self.chamadas += 1
                self.seg += time.time() - t0
            registrar_uso(chamadas=1)
