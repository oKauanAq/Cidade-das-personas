"""Testes OFFLINE da v2 (provedor simulado). Rodar na pasta do projeto: python -m unittest discover -s testes -v"""
import argparse
import sys
import tempfile
import unittest
from collections import Counter
from datetime import date
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

import painel as P  # noqa: E402
import painel2 as V2  # noqa: E402
from painel_v2 import nucleos as N  # noqa: E402
from painel_v2 import projeto as J  # noqa: E402
from painel_v2 import rodada as R  # noqa: E402
from painel_v2 import desempenho as D  # noqa: E402
from painel_v2 import orcamento as OR  # noqa: E402
from painel_v2 import telas as TL  # noqa: E402


def args(**k):
    base = dict(projeto="exemplo-video", modo="roteiro", entrada="entradas/exemplo-video-a", entrada_b=None, n=20, semente=42, debate=False, rapida=True, simulado=True,
                forcar_gratis=False, com_memoria=False, sem_boletim=False, provedores=None, workers=4)
    base.update(k)
    return argparse.Namespace(**base)


class Nucleos(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.n = N.carregar()

    def test_cem_unicos(self):
        self.assertEqual(len(self.n), 100)
        self.assertEqual(len({x["nome"] for x in self.n}), 100)
        self.assertEqual([x["id"] for x in self.n], [f"P{i:03d}" for i in range(1, 101)])

    def test_diversidade_abaixo_do_limite(self):
        sims = N.similaridades(self.n)
        self.assertLessEqual(sims[0][0], J.cfg()["nucleos"]["limite_similaridade"])

    def test_cotas(self):
        d = N.distribuicao(self.n)
        self.assertEqual(d["regiao"]["Sudeste"], 42)
        self.assertEqual(d["regiao"]["Norte"], 8)
        self.assertEqual(d["genero"]["mulher"], 51)
        self.assertEqual(len(d["estilo"]), 8)
        self.assertGreaterEqual(min(d["estilo"].values()), 12)
        self.assertTrue(all(not (x["escolaridade"] == "pós-graduação" and x["idade"] < 27) for x in self.n))

    def test_big_five_distintos(self):
        self.assertEqual(len({tuple(x["big_five"].values()) for x in self.n}), 100)

    def test_deterministico(self):
        a = N.gerar(100, 2026)
        b = N.gerar(100, 2026)
        self.assertEqual(a, b)


class Vestimenta(unittest.TestCase):
    def test_proporcao_60_20_10_10(self):
        for proj in ("exemplo-pagina", "exemplo-video"):
            c = Counter(v["segmento"] for v in J.carregar_vestimenta(proj))
            self.assertEqual((c["alvo"], c["vizinho"], c["fora"], c["cetico"]), (60, 20, 10, 10))

    def test_subconjunto_rapido_20(self):
        ps = J.montar_personas("exemplo-video", N.carregar(), 20, 42)
        c = Counter(p["segmento"] for p in ps)
        self.assertEqual((c["alvo"], c["vizinho"], c["fora"], c["cetico"]), (12, 4, 2, 2))

    def test_mesma_pessoa_vestimentas_diferentes(self):
        a = {v["id"]: v for v in J.carregar_vestimenta("exemplo-pagina")}
        b = {v["id"]: v for v in J.carregar_vestimenta("exemplo-video")}
        self.assertTrue(any(a[i]["ocupacao"] != b[i]["ocupacao"] for i in a))

    def test_claude_10_por_cento(self):
        ps = J.montar_personas("exemplo-pagina", N.carregar(), 100, 42)
        ids = J.escolher_claude(ps, J.cfg()["claude"], 100)
        self.assertEqual(len(ids), 10)
        self.assertEqual(sum(1 for p in ps if p["id"] in ids and p["segmento"] == "cetico"), 4)


class Boletim(unittest.TestCase):
    def test_vencimento_em_7_dias(self):
        ok = J.estado_boletim("exemplo-video", hoje=date(2026, 12, 15))
        self.assertTrue(ok["ok"])
        vencido = J.estado_boletim("exemplo-video", hoje=date(2026, 12, 17))
        self.assertFalse(vencido["ok"])
        self.assertIn("VENCIDO", vencido["aviso"])

    def test_sem_boletim_avisa(self):
        self.assertIn("SEM BOLETIM", J.estado_boletim("projeto-que-nao-existe")["aviso"])


class Rodada(unittest.TestCase):
    def test_rapida_simulada(self):
        out = V2.executar(args())
        self.assertEqual(len(out["res"]), 20)
        self.assertEqual(sum(1 for r in out["res"] if r["ok"]), 20)
        self.assertIsNone(out["claude"])
        self.assertIsNone(out["ata"])

    def test_ab(self):
        out = V2.executar(args(entrada_b="entradas/exemplo-video-b"))
        self.assertTrue(out["ab"])
        self.assertTrue(all(r["ok"] for r in out["res"]))

    def test_completa_com_debate(self):
        out = V2.executar(args(projeto="exemplo-pagina", modo="pagina", entrada="entradas/exemplo-pagina", n=100, debate=True, rapida=False))
        ata = out["ata"]
        self.assertEqual(len(ata["participantes"]), 12)
        em_par = {x for p in ata["pares"] for x in (p["a"], p["b"])}
        self.assertEqual(em_par, {p["id"] for p in ata["participantes"]})
        self.assertEqual(len(ata["fechamento"]), 12)
        self.assertTrue(out["checagem"]["feita"])
        self.assertIn("Rodada 3", R.ata_md(ata, out["regra_debate"], out["checagem"]))

    def test_boletim_vencido_bloqueia_sem_simulado(self):
        # sem --simulado e sem boletim, a rodada não segue (sai com a mensagem); aqui só conferimos o estado
        self.assertFalse(J.estado_boletim("projeto-que-nao-existe")["ok"])

    def test_v1_continua(self):
        pub = P.yml(RAIZ / "publicos" / "exemplo-video.yaml")
        self.assertEqual(len(P.gerar_personas(pub, 20, 42)), 20)


class Canario(unittest.TestCase):
    def test_defeito_plantado_preco(self):
        with tempfile.TemporaryDirectory() as t:
            ent = Path(t) / "pagina"
            ent.mkdir()
            (ent / "pagina.txt").write_text("Escala de Balcão 5x2. Monte a escala do seu balcão em 10 minutos. Apenas R$ 27 hoje. Compre agora.", encoding="utf-8")
            dest, mudou = R.criar_canario(ent, "pagina", Path(t) / "canario")
            self.assertTrue(mudou)
            self.assertNotIn("R$", (dest / "pagina.txt").read_text(encoding="utf-8"))
            cfg = J.cfg()
            limpo = V2.executar(args(projeto="exemplo-pagina", modo="pagina", entrada=str(ent)))
            sujo = V2.executar(args(projeto="exemplo-pagina", modo="pagina", entrada=str(dest)))
            d_limpo = R.detectou("pagina", limpo["res"], False, cfg)
            d_sujo = R.detectou("pagina", sujo["res"], False, cfg)
            self.assertTrue(d_sujo["passou"], d_sujo)
            self.assertLess(d_limpo["pct"], d_sujo["pct"])

    def test_roteiro_remove_gancho(self):
        self.assertEqual(R._clausulas_canario("roteiro", "Gancho forte aqui. Segue a história do santo."), "Segue a história do santo.")


class Desempenho(unittest.TestCase):
    """ERS-v2 seção 8: desempenho por persona, sala equilibrada, orçamento, conferência de números."""
    PAGINA = "Escala de Balcão 5x2. Monte a escala do seu balcão em 10 minutos. Apenas R$ 27 hoje. Compre agora e receba 3 modelos prontos."

    def _res(self, pid, objecao, frase, seg="alvo", erros=None, cetico=False):
        p = {"id": pid, "segmento": seg, "nome": pid, "idade": 30, "ocupacao": "balconista"}
        return {"persona": p, "ok": True, "provedor": "x", "erros": erros or [], "resposta": {"objecao": objecao, "frase_que_prendeu": frase, "nota_clareza": 6}}

    def test_inventou_preco_zera(self):
        mats = [{"nome": "a", "texto": self.PAGINA, "imagens": []}]
        r1 = self._res("P001", "Achei caro: R$ 22 por isso?", "Apenas R$ 27 hoje")
        r2 = self._res("P002", "Não entendi o que são os modelos prontos da escala", "Monte a escala do seu balcão em 10 minutos")
        d = D.pontuar([r1, r2], {"campos": []}, False, mats, "")
        self.assertEqual(d["P001"]["nota"], 0.0)
        self.assertIn("R$ 22", d["P001"]["inventou"])
        self.assertGreaterEqual(d["P002"]["nota"], 7.0)
        self.assertEqual(d["P002"]["inventou"], [])

    def test_conferencia_de_numeros(self):
        self.assertEqual(D.numeros_sem_base("custa R$ 22 e são 5 dias", self.PAGINA), ["R$ 22"])
        self.assertEqual(D.numeros_sem_base("custa R$ 27", self.PAGINA), [])

    def test_json_nao_de_primeira_perde_ponto(self):
        mats = [{"nome": "a", "texto": self.PAGINA, "imagens": []}]
        a = self._res("P001", "Quero saber os modelos prontos da escala", "Monte a escala do seu balcão")
        b = self._res("P002", "Quero saber os modelos prontos da escala", "Monte a escala do seu balcão", erros=["groq:formato(falta x)"])
        d = D.pontuar([a, b], {"campos": []}, False, mats, "")
        self.assertEqual(d["P001"]["nota"] - d["P002"]["nota"], 1.0)

    def _sala(self, n_alto=30):
        pers, res, nota, des = [], [], {}, {}
        for i in range(1, 41):
            seg = "cetico" if i > 36 else "alvo"
            pid = f"P{i:03d}"
            pers.append({"id": pid, "segmento": seg, "nome": pid})
            nota[pid] = 9 - (i % 9) * 0.5
            des[pid] = {"nota": 9.0 if i <= n_alto else 5.0, "inventou": []}
        return pers, res, nota, des

    def test_sala_equilibrada_e_eliminatoria(self):
        pers, res, nota, des = self._sala(30)
        sc = {"tamanho": 12, "desempenho_minimo": 7, "max_candidatas_sem_eliminatoria": 20, "min_a_favor": 4, "min_contra": 4, "min_ceticos": 2}
        chamado = []
        esc, regra, info = D.selecionar_sala(pers, res, des, nota, sc, eliminar=lambda c: chamado.append(len(c)) or c[:12])
        self.assertTrue(info["eliminatoria"])
        self.assertEqual(chamado, [30])
        self.assertEqual(len(esc), 12)
        e = info["equilibrio"]
        self.assertGreaterEqual(e["favor"], 4)
        self.assertGreaterEqual(e["contra"], 4)
        self.assertGreaterEqual(e["ceticos"], 2)
        self.assertTrue(info["marcadas_fracas"])          # céticos têm desempenho 5 neste cenário: entram marcados

    def test_quem_inventou_nao_entra_na_sala(self):
        pers, res, nota, des = self._sala(15)
        des["P001"] = {"nota": 0.0, "inventou": ["R$ 22"]}
        sc = {"tamanho": 12, "desempenho_minimo": 7, "max_candidatas_sem_eliminatoria": 20, "min_a_favor": 4, "min_contra": 4, "min_ceticos": 2}
        esc, regra, info = D.selecionar_sala(pers, res, des, nota, sc)
        self.assertNotIn("P001", [p["id"] for p in esc])
        self.assertIn("P001", info["excluidas_por_invencao"])
        self.assertFalse(info["eliminatoria"])

    def test_orcamento_troca_automatica(self):
        orc = OR.ler()
        self.assertTrue(OR.decidir(False, orc, leitor=lambda c: {"sessao": 10, "semana": 81})["so_gratis"])
        self.assertTrue(OR.decidir(False, orc, leitor=lambda c: {"sessao": 95, "semana": 10})["so_gratis"])
        self.assertFalse(OR.decidir(False, orc, leitor=lambda c: {"sessao": 10, "semana": 79})["so_gratis"])
        self.assertTrue(OR.decidir(True, orc, leitor=lambda c: {"sessao": 0, "semana": 0})["so_gratis"])

    def test_telas_fatia_pagina_inteira(self):
        try:
            from PIL import Image
        except ImportError:
            self.skipTest("sem Pillow")
        with tempfile.TemporaryDirectory() as t:
            f = Path(t) / "pag.png"
            Image.new("RGB", (400, 3000), "white").save(f)
            g = Path(t) / "tela.png"
            Image.new("RGB", (400, 700), "white").save(g)
            m = [{"nome": "a", "texto": "", "imagens": [f, g]}]
            r = TL.fatiar_materiais(m, Path(t) / "out")
            self.assertEqual(len(m[0]["imagens"]), 4)      # 3 telas + a imagem que já era tela
            self.assertEqual(len(r["fatiadas"]), 1)

    def test_rodada_completa_simulada_tem_desempenho_e_consumo(self):
        out = V2.executar(args(projeto="exemplo-pagina", modo="pagina", entrada="entradas/exemplo-pagina", n=100, debate=True, rapida=False))
        self.assertEqual(len(out["desemp"]), 100)
        self.assertEqual(len(out["ata"]["participantes"]), 12)
        self.assertIn("equilibrio", out["sala_info"])
        self.assertGreater(out["consumo"]["total_chamadas"], 100)


if __name__ == "__main__":
    unittest.main()
