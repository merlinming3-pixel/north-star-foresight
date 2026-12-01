<div align="center">

# North Star Foresight · 北极星前瞻预测

**Turning a vague business question into evidence-backed, falsifiable industry foresight.**

[中文](README.md) · **English** · [🔎 Online evidence libraries](https://merlinming3-pixel.github.io/north-star-foresight/)

</div>

---

## What it is

**North Star** is a multi-agent foresight system. You give it a question such as:

> Standing in November 2026, which new business models will emerge in China's online commerce in the AI era (2026–2030)? Which will succeed, which will fail, and why?

Instead of producing a paragraph that merely *sounds* right, it runs a fixed pipeline — **checklist → evidence retrieval → coverage checks → deduction → adversarial critique → revision → report**. Every business model it identifies comes with a success/failure call, a confidence level, a take-off window, a potential size, and the evidence cards behind it.

This repository publishes North Star's **full architecture** (rules, code, sub-agent instructions, industry checklists), its **backtests**, and **four complete industry deductions**.

> 🔎 **See it without installing anything:** the full evidence libraries are online at **[merlinming3-pixel.github.io/north-star-foresight](https://merlinming3-pixel.github.io/north-star-foresight/)**. Click any judgment to see the cells and evidence cards it rests on, with source links and publication dates. (Interface in Chinese; the US pet backtest is also available in English.)

---

## Results: what it found

Each "landscape" chart below places every business model by **potential size** and **confidence**; colour shows the success/failure call (green = success, amber = partial success, red = failure / boom-then-bust). Charts are in Chinese.

### China online commerce in the AI era (2026–2030)

1,194 evidence cards · 25 business models · Core judgment: AI mainly changes *how people decide what to buy*, not *who places the order*.

![China online commerce: landscape](docs/images/landscape_aitrade2026.png)

### US social media & content industry in the AI era (2026–2030)

1,285 evidence cards · 26 business models + 6 custom deep dives.

![US social media & content: landscape](docs/images/landscape_aisocial2026.png)

### Work, learning, social life & entertainment for individuals in China (2026–2030)

2,444 evidence cards · 38 business models · Core judgment: AI embedded in the big super-apps takes off; most stand-alone new products still won't by 2030.

![China personal AI: landscape](docs/images/landscape_aiperson2026.png)

### Backtest: US pet industry (standing at June 2019, forecasting 2019–2022)

951 evidence cards · 24 business models · Blind-scored against what actually happened: tied with a memory-based AI baseline, with better calibration.

![US pet industry backtest: landscape](docs/images/landscape_uspet2019.png)

---

## How it works

### The main line of a run

| Step | What happens | Who does it |
|---|---|---|
| 1 Register | Question, region, reference country, cut-off date and time window are registered once; every later instruction is generated from them by code | Orchestrator + code |
| 2 Checklist | List the categories, forces, reference-country analogues and key drivers to investigate, from an industry checklist | List retriever |
| 3 Evidence | Round 1 covers the ground; round 2 adds primary sources. Each card records source, data period and primary/secondary | Retrievers |
| 4 Targeted follow-up | A draft deduction exposes the "key cells" the conclusions depend on most but are weakly evidenced; only those are researched further | Deducer, checkers |
| 5 Second-order deduction | Cross platforms × regulation × reference country to find models outside the checklist | Large model |
| 6 Formal deduction | **A fresh sub-agent** re-deduces from the full evidence without reading the draft | Formal deducer |
| 7 Critique & revision | An independent critic raises objections, classified as new evidence / rule violation / judgment, each handled explicitly | Critic, deducer |
| 8 Scoring (backtests) | Answers are anonymised and blind-matched; scores are computed by code | Blind scorer + code |
| 9 Report | Drafting, review, assembly and delivery checks; PDF / Word plus evidence library | Writer, reviewer |

Anything mechanical — counting, comparing, stopping decisions, scoring, timeliness checks — is done by code; only judgment is left to sub-agents.

### Evidence must pass first

Each category is checked across six facets: scale & adoption, unit economics, players & structure, regulation, user behaviour, reference-country analogue. **A cell counts as covered only with ≥2 independent sources including ≥1 primary source.** Gaps automatically generate follow-up retrieval tasks; each cell is tried at most twice (the most critical ones may get a third try from a new angle).

![Evidence library: coverage grid](docs/images/evidence_grid.png)

### Every judgment can be checked

Each business model states its outcome, take-off window, confidence, assumptions and uncertainties (including the critic's additions), followed by the cells it depends on and all supporting evidence cards with source links, dates and initial credibility ratings.

![Evidence library: a business model and its evidence cards](docs/images/evidence_form.png)

### Three firewalls against self-persuasion

- **The formal deducer never reads the draft**, so first impressions don't carry through to conclusions.
- **The critic never reads drafts or other versions**; it attacks only the formal deduction itself.
- **In backtests the answer key is invisible to the deduction side**: a sealed list is written by an independent agent and nobody reads it before scoring.

### Cut-off discipline

- **Backtests**: deduce from a past date without using any later information or memory; material published after the cut-off is automatically flagged as hindsight and excluded from evidence.
- **Live runs**: every figure uses the latest available release (daily data such as FX rates use the cut-off day), and reports must pass a timeliness check before export.

---

## Backtests: forecast from the past, then check against reality

Maximum score 48. The "baseline" is a general-purpose AI answering from memory, as a reference point.

| Backtest | North Star (before / after critique) | Baseline |
|---|---|---|
| India (2016 → 2017–2021) | 29 / 26 | 33 |
| Indonesia (2016) | 30 / 30 | 38 |
| Brazil (2016) | A 21 / 20, B 24 | 43 |
| Vietnam retail & food service (2016) | A 38 / 36, B 35 / 34 | 45 |
| Korea consumer attitudes (2019) | A 19 / 19, B 20 / 20 | 33 |
| Korea (re-run) | A 24 / 24, B 26 / 22 | 33 |
| US pet industry (2019 → 2019–2022) | A 41 / 40, B 39 / 39 | 41 |

Scores have risen as the architecture evolved; the latest backtest tied the baseline for the first time, with better calibration. Note that the baseline draws on the model's *memory* of what happened, which North Star is not allowed to use, so the comparison is strict on North Star. **Every backtest's post-mortem and the rule changes it led to are in `docs/` — unflattering numbers included.**

---

## Repository contents

| Path | Contents |
|---|---|
| `docs/运行架构v3.md` | **The authoritative rulebook** (Chinese). Layer 1 explains the design; layer 2 (L0–L14) lists every rule; appendix D is the glossary |
| `docs/使用说明.md` | Command manual: orchestrator and step-by-step runs |
| `docs/回测*.md` | Backtest post-mortems |
| `tuiyan/` | Pipeline code: entry `cli.py`, orchestrator `orchestrate.py`, post-critique versions `critique.py`, report rendering |
| `tuiyan/templates/` | Instructions for each sub-agent role |
| `config/` | Framework parameters (`framework.json`), industry checklists, report glossary |
| `runs/` | Full state and outputs of each run: lists, evidence cards, coverage grids, deductions, critiques, revisions, reports and charts |
| `runs/*_eval/` | Backtest sealed lists, anonymised answers and scores |
| `viewer/` | Evidence-library pages and their generators |
| `tests/` | Regression tests |

---

## Quick start

**Requires** Python 3 and [Claude Code](https://claude.com/claude-code) (sub-agents currently run on Claude). Command arguments are in Chinese.

```bash
# 1. Register a question (see docs/使用说明.md for arguments)
python3 -m tuiyan.cli init runs/<name> --问题 "…" --地区 … --参照国 … --截止日 … --时间窗 … --档位 标准 --核对表 自动

# 2. Ask the orchestrator for the next batch of tasks and hand them to sub-agents
python3 -m tuiyan.orchestrate next runs/<name>

# 3. After each batch returns, report it done and get the next; or use `run` unattended
python3 -m tuiyan.orchestrate next runs/<name> --done <task-id>
```

Run the tests:

```bash
python3 -m tests.test_pipeline && python3 -m tests.test_orchestrate
```

When the repository is opened in Claude Code, `CLAUDE.md` tells the AI how to take over a run.

---

## License: non-commercial use only

Licensed under **[PolyForm Noncommercial License 1.0.0](LICENSE.md)**.

- ✅ **Allowed**: personal study and research, teaching, use by non-profit organisations, modification and non-commercial sharing (keep the license and copyright notice).
- ❌ **Not allowed**: any commercial use, including offering paid services, selling reports, or building it into commercial products, whether original or modified.
- For a commercial license, contact the author first.

> Because commercial use is restricted, this project is "source-available" rather than "open source" in the OSI sense.

---

## Contact & discussion

We published the architecture to discuss with more people **which new business models AI will create across industries, and how to make foresight more reliable.**

- Questions, rule loopholes, and your own backtests or deductions are welcome in Issues;
- So are conversations about method, evidence standards and where things are heading.

📮 **Contact**: 18211131052@163.com
