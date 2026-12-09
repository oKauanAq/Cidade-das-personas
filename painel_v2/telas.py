"""Páginas entram por TELA (ERS-v2 8.3): print de página inteira vira 3 telas (1ª, meio, fim). Lição da v1: o print inteiro fez ~7 personas "ler" um R$ 22 que não existe."""
from __future__ import annotations

from pathlib import Path

RAZAO_PAGINA_LONGA = 2.2      # altura/largura acima disto = página inteira, não uma tela


def fatiar_imagem(img: Path, destino: Path, telas: int = 3) -> list[Path]:
    """Devolve a própria imagem se for uma tela normal; senão 3 recortes (começo, meio, fim) com altura de ~1,8x a largura, com leve sobreposição."""
    try:
        from PIL import Image
    except ImportError:
        return [img]
    with Image.open(img) as im:
        w, h = im.size
        if w <= 0 or h / w <= RAZAO_PAGINA_LONGA:
            return [img]
        alt = int(w * 1.8)
        topos = [0, max(0, (h - alt) // 2), max(0, h - alt)]
        destino.mkdir(parents=True, exist_ok=True)
        out = []
        for k, y in enumerate(topos[:telas], 1):
            f = destino / f"{img.stem}__tela{k}.png"
            im.convert("RGB").crop((0, y, w, min(h, y + alt))).save(f)
            out.append(f)
        return out


def fatiar_materiais(mats: list[dict], destino: Path) -> dict:
    """Troca, em cada material, as imagens de página inteira pelas 3 telas. Devolve um resumo para o rastro."""
    resumo = {"fatiadas": [], "mantidas": 0}
    for m in mats:
        novas = []
        for im in m["imagens"]:
            partes = fatiar_imagem(Path(im), destino / m["nome"])
            if len(partes) > 1:
                resumo["fatiadas"].append(f"{m['nome']}/{Path(im).name} -> {len(partes)} telas")
            else:
                resumo["mantidas"] += 1
            novas += partes
        m["imagens"] = novas
    return resumo
