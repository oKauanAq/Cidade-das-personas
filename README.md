# Cidade das Personas

**Teste sua página, criativo ou roteiro com até 100 pessoas simuladas antes de gastar com anúncio ou postar.**
[English version](README.en.md)

Cada persona tem uma personalidade fixa (jeito de decidir, relação com dinheiro, uso do celular) e "veste" o seu projeto: 60% público-alvo, 20% vizinhos, 10% fora do público e 10% céticos. Elas avaliam o material sozinhas, as mais úteis vão para a **Mesa de Debate**, e no fim sai um relatório com o que confundiu, as objeções e a frase que mais prendeu.

> ⚠️ **Reação simulada, não depoimento e não previsão de venda.** Serve para achar confusão e objeção antes de gastar. O teste real continua sendo a verdade.

## Como funciona
1. **Avaliação cega:** cada persona avalia sozinha (atenção, clareza, desejo, confiança; objeção; o que confundiu).
2. **Mesa de Debate:** um grupo equilibrado (quem gostou, quem não gostou, céticos) debate em 3 rodadas com um moderador neutro: abertura, confronto e fechamento ("quem mudou de ideia e por quê").
3. **Varredura final:** uma pessoa ou um modelo forte lê tudo e decide o que mudar.

Proteções embutidas: sonda dos modelos antes de rodar, disjuntor quando um modelo bate o limite, resposta vazia conta como falha, número citado que não existe no material é marcado, e o debate não abre sem quórum.

Veja um [exemplo de relatório](docs/exemplo-de-relatorio.md).

## Ligue a sua IA
Qualquer modelo compatível com a API da OpenAI. Edite `config/provedores.yaml` (já vem com Gemini, Groq, OpenRouter e NVIDIA) e coloque as chaves em `.env` (veja `.env.example`). Cada persona é avaliada por um modelo diferente, em rodízio.

## Começo rápido
```bash
pip install pyyaml
python painel2.py --vestir exemplo-video            # veste as personas no projeto de exemplo
python painel2.py --rapida --simulado --projeto exemplo-video --modo roteiro --entrada entradas/exemplo-video-a --entrada-b entradas/exemplo-video-b
python testes/test_v2.py && python testes/test_ritmo.py
```
Tire o `--simulado` para rodar com modelos de verdade. Modos: `pagina`, `criativo`, `roteiro`, `oferta`, `nome`, `tela-app`, `capa`, `legenda` (crie novos em `config/modos/`).

## Seu projeto
1. Crie `publicos/<seu-projeto>.yaml` (segmentos e proporções) e `projetos/<seu-projeto>/projeto.yaml`.
2. `python painel2.py --vestir <seu-projeto>`
3. `python painel2.py --boletim <seu-projeto>` e preencha o boletim do momento (o que está acontecendo agora; vence em 7 dias).
4. Rode e leia o arquivo `-PARA-VARREDURA.md` em `saidas/`.

## Versão completa
Esta é a versão aberta do motor. Aqui a Mesa de Debate é simples: senta metade de quem gostou mais e metade de quem gostou menos, com céticos garantidos, e fica de fora quem citar número que não existe no material. Ficam fora desta versão: a nota de desempenho de cada persona, a seleção da mesa por desempenho com rodada eliminatória e juiz por modelo, a calibração com resultados reais por área e a metodologia de varredura. Interesse: abra uma issue.

Licença MIT · © 2026 Kauãn Souza de Aquino
