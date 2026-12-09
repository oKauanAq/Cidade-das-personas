"""v2.2: disjuntor, resposta vazia, cota diária, sonda e portão do debate (offline)."""
import sys, time, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import painel as P
from painel_v2 import ritmo as RT


class Falso(P.Provedor):
    def __init__(self, nome, respostas, imagem=False):
        super().__init__(nome, {"modelo": nome, "rpm": 100000, "aceita_imagem": imagem}, "x")
        self.respostas = list(respostas)

    def chamar(self, s, u, i, m=2200):
        self.chamadas += 1
        return self.respostas.pop(0) if self.respostas else (200, "ok")


class TestRitmo(unittest.TestCase):
    def test_429_seguidos_abre_circuito(self):
        pv = RT.envolver(Falso("g", [(429, "slow down"), (429, "slow down")]))
        pv.chamar("", "", [])
        self.assertTrue(RT.disponivel(pv))
        pv.chamar("", "", [])
        self.assertFalse(RT.disponivel(pv))
        s, _ = pv.chamar("", "", [])
        self.assertEqual(s, "INDISPONIVEL")

    def test_cota_diaria_fecha_rodada(self):
        pv = RT.envolver(Falso("o", [(429, "Rate limit exceeded: free-models-per-day")]))
        pv.chamar("", "", [])
        self.assertTrue(pv._r["esgotado"])
        self.assertIsNone(RT.proxima_reabertura([pv]))

    def test_vazio_nao_e_sucesso(self):
        pv = RT.envolver(Falso("claude", [(200, "   "), (200, "")]))
        self.assertEqual(pv.chamar("", "", [])[0], "VAZIO")
        pv.chamar("", "", [])
        self.assertTrue(pv._r["esgotado"])          # Claude vazio 2x = conta no limite

    def test_texto_de_limite_vira_429(self):
        pv = RT.envolver(Falso("claude", [(200, "You've hit your usage limit")]))
        self.assertEqual(pv.chamar("", "", [])[0], 429)

    def test_sonda_tira_quem_nao_responde(self):
        bom, ruim = Falso("a", [(200, "ok")]), Falso("b", [(401, "chave inválida")])
        vivos, linhas = RT.preparar([bom, ruim])
        self.assertEqual([p.nome for p in vivos], ["a"])
        self.assertEqual(len(linhas), 2)

    def test_descricao_de_imagem_vai_para_o_texto(self):
        pv = RT.envolver(Falso("vis", [(200, 'Texto na tela: "TRÊS CRIANÇAS"')], imagem=True))
        mats = [{"nome": "m", "texto": "roteiro", "imagens": [Path(__file__)]}]
        aviso = RT.descrever_imagens(mats, [pv], {"nome": "roteiro"})
        self.assertIn("TRÊS CRIANÇAS", mats[0]["texto"])
        self.assertIn("🟢", aviso)


if __name__ == "__main__":
    unittest.main()
