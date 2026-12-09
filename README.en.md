# Cidade das Personas (City of Personas)

**Test your landing page, ad or short-video script with up to 100 simulated people before you spend on ads or post.**
[Versão em português](README.md)

Each persona has a fixed personality (decision style, relationship with money, phone habits) and "dresses" for your project: 60% target audience, 20% neighbors, 10% outside the audience and 10% skeptics. They review the material on their own, the most useful ones go to the **Debate Table** (Mesa de Debate), and you get a report with what confused people, their objections and the line that hooked them.

> ⚠️ **Simulated reactions, not testimonials and not a sales forecast.** Use it to find confusion and objections before spending. Real-world testing is still the truth.

## How it works
1. **Blind review:** each persona reviews alone (attention, clarity, desire, trust; objection; what confused them).
2. **Debate Table:** a balanced group (liked it, didn't, skeptics) debates in 3 rounds with a neutral moderator: opening, confrontation and closing ("who changed their mind and why").
3. **Final sweep:** a person or a strong model reads everything and decides what to change.

Built-in safeguards: provider probe before running, circuit breaker when a model hits its rate limit, empty answers count as failures, numbers not present in the material are flagged, and the debate won't open without quorum.

## Plug in your AI
Any OpenAI-compatible model. Edit `config/provedores.yaml` (Gemini, Groq, OpenRouter and NVIDIA included) and put your keys in `.env` (see `.env.example`). Personas rotate across models.

## Quick start
```bash
pip install pyyaml
python painel2.py --vestir exemplo-video
python painel2.py --rapida --simulado --projeto exemplo-video --modo roteiro --entrada entradas/exemplo-video-a --entrada-b entradas/exemplo-video-b
python testes/test_v2.py && python testes/test_ritmo.py
```
Remove `--simulado` to run with real models. The interface and prompts are in Portuguese (Brazil).

## Full version
This is the open engine. Here the Debate Table is simple: half the most positive and half the most negative reviewers, with skeptics guaranteed, and anyone citing a number that is not in the material is left out. Not included: per-persona performance scores, performance-based table selection with an elimination round and model judge, calibration against real results by area, and the final-sweep methodology. Interested? Open an issue.

MIT License · © 2026 Kauãn Souza de Aquino
