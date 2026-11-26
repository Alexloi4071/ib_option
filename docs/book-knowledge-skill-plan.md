# Book Knowledge Skill Design Plan

## Goal

Build a local skill system that lets Codex use the books and extracted references under `book/` during:

- options analysis
- volatility analysis
- quantitative strategy design
- code generation
- code review
- strategy validation

The design should help Codex use the book knowledge as a retrieval layer, not as a replacement for the trading system's live code and data pipeline.

## Short Answer

Yes, this is possible.

The correct design is not:

- load full PDFs into context
- let Codex quote or reason from whole books directly
- mix book text into production logic blindly

The correct design is:

1. Normalize each book into structured local references.
2. Build one or more skills that know how to select the right book by task.
3. Retrieve only the relevant chapter/section/figure on demand.
4. Force Codex to separate:
   - book theory
   - system implementation
   - current market data
5. Require Codex to label whether a conclusion came from:
   - codebase behavior
   - book/reference guidance
   - live data or API output

## What You Already Have

Your `book/` layout is already close to a usable knowledge base.

Representative structure:

```text
book/
  Option_Volatility_n_Pricing_-_Sheldon_Natenberg/
    doc.md
    text.md
    text.txt
    manifest.json
    assets/images/...
  Advances_in_Financial_Machine_Learning_-_Marcos_Lopez_de_Prado/
    doc.md
    text.md
    text.txt
    manifest.json
    assets/images/...
  *.pdf
```

This is enough to build a skill-friendly retrieval workflow.

## Recommended Design

Use a 3-layer design.

### Layer 1: Source Layer

Keep `book/` as the raw library.

For each book:

- PDF = source original
- `text.md` = main extracted text for retrieval
- `doc.md` = higher-level cleaned notes or chapter summaries
- `text.txt` = fallback plain text
- `manifest.json` = metadata and navigation
- `assets/images/` = figures, charts, formulas, tables

Do not make the skill load PDFs by default.
Use `text.md`, `doc.md`, and `manifest.json` as the primary retrieval targets.

### Layer 2: Knowledge Index Layer

Add a local structured index outside `book/`, for example:

```text
knowledge/
  books/
    catalog.json
    topic-map.json
    chapter-index.json
```

This layer should be generated from the `book/` folders, not maintained manually.

Suggested fields:

```json
{
  "book_id": "natenberg-option-volatility-pricing",
  "title": "Option Volatility and Pricing",
  "author": "Sheldon Natenberg",
  "topics": [
    "volatility",
    "volatility surface",
    "delta",
    "gamma",
    "vega",
    "trading adjustments",
    "market making"
  ],
  "strengths": [
    "volatility trading intuition",
    "greeks interaction",
    "professional options trading language"
  ],
  "weaknesses": [
    "not a production software design guide",
    "not a live data architecture reference"
  ],
  "primary_files": {
    "summary": "book/.../doc.md",
    "text": "book/.../text.md",
    "manifest": "book/.../manifest.json"
  }
}
```

Also build a topic-to-book map:

```json
{
  "iv-rank": [
    "natenberg-option-volatility-pricing",
    "sinclair-positional-option-trading"
  ],
  "position-sizing": [
    "passarelli-trading-options-greeks",
    "mcmillan-options-as-a-strategic-investment"
  ],
  "meta-labeling": [
    "lopez-de-prado-afml"
  ]
}
```

### Layer 3: Skill Layer

Do not put all knowledge into one giant skill body.

Use:

1. One top-level orchestration skill
2. Several focused reference files
3. Optional helper scripts for indexing and retrieval

Recommended skill name:

`options-quant-book-research`

## Proposed Skill Structure

```text
.codex/
  skills/
    options-quant-book-research/
      SKILL.md
      agents/openai.yaml
      references/
        book-selection.md
        options-volatility.md
        strategy-construction.md
        quant-research.md
        implementation-rules.md
      scripts/
        build_book_catalog.py
        search_book_refs.py
        extract_book_context.py
```

## What the Skill Should Do

The skill should teach Codex to do this workflow:

1. Understand the task type.
2. Decide whether book knowledge is needed.
3. Pick the right book family.
4. Retrieve only the relevant local extracted files.
5. Summarize the theory into implementation rules.
6. Cross-check against the actual codebase.
7. Keep theory and production behavior separate.
8. Use book knowledge as guidance, not as unchecked authority.

## Skill Trigger Design

The skill should trigger for requests like:

- "use the books to improve this options strategy"
- "based on Natenberg / Sinclair / McMillan, how should this module work"
- "use the quant books to review this strategy logic"
- "design a volatility strategy using the references in book/"
- "compare current implementation against the books"
- "extract best practices from the book materials for this module"

The skill should not trigger for:

- simple bug fixes unrelated to strategy logic
- pure infra issues
- API wiring unrelated to options/quant theory

## Book Role Mapping

Use each book for a clearly bounded role.

### Options and Volatility Books

Use these mainly for:

- option structures
- payoff logic
- greeks interpretation
- volatility regime logic
- strike/expiry selection heuristics
- adjustment logic
- trade management ideas

Examples:

- `Option_Volatility_n_Pricing_-_Sheldon_Natenberg`
  - volatility concepts
  - greeks interaction
  - surface/skew intuition
- `Positional_Option_Trading_An_Advanced_Guide_-_Euan_Sinclair`
  - professional options trading framing
  - expectancy and risk
  - position construction
- `Options_as_a_Strategic_Investment_-_Lawrence_G_McMillan`
  - strategy catalog
  - rule-based options structures
- `Trading_Options_Greeks_-_Dan_Passarelli`
  - practical greeks-based management

### Quant / ML / Finance Books

Use these mainly for:

- labeling
- validation
- overfitting control
- feature engineering
- walk-forward design
- backtest hygiene
- portfolio/risk ideas

Examples:

- `Advances_in_Financial_Machine_Learning_-_Marcos_Lopez_de_Prado`
  - meta-labeling
  - purged CV
  - feature importance
  - backtest discipline
- `Python_for_Finance_Mastering_Data-Driven_Finance_-_Yves_Hilpisch`
  - implementation structure
  - quantitative coding patterns

## Critical Design Rule

Never let the skill directly convert book text into production code without a translation step.

Always force this intermediate output:

```text
Book principle
-> local interpretation
-> system-level rule
-> affected modules/files
-> testable acceptance criteria
```

Example:

```text
Book principle:
High IV favors premium-selling structures.

Local interpretation:
If IV is relatively elevated and trend confidence is weak, avoid long premium as default.

System rule:
In strategy recommendation, when IV regime is high and direction confidence is low, rank short-vol or neutral structures above long calls/puts.

Affected modules:
- calculation_layer/strategy_recommendation.py
- output_layer/report_generator.py

Acceptance checks:
- strategy ranking changes only when IV inputs are present and reliable
- missing IV Rank must not be silently replaced with fake constants
- report must state whether recommendation used fallback volatility logic
```

## Why a Single Giant Skill Is a Bad Design

A single skill with all books embedded will fail because:

- context cost is too high
- wrong books will be loaded for the wrong task
- Codex will overfit to prose instead of code behavior
- maintenance becomes impossible

So the right pattern is:

- small SKILL.md
- selective reference loading
- helper scripts for discovery

## Recommended SKILL.md Behavior

Your `SKILL.md` should stay procedural and short.

It should say, in effect:

1. Classify the task:
   - volatility
   - strategy structure
   - greeks/risk
   - quant validation
   - implementation review
2. Load only the relevant reference file.
3. Search the local book catalog for matching books/topics.
4. Read only the matching `doc.md`, `manifest.json`, and narrow ranges from `text.md`.
5. Translate findings into implementation rules.
6. Check the actual code before recommending changes.
7. Distinguish theory issues from code issues.

## Recommended Reference Files

### `references/book-selection.md`

Purpose:
Map tasks to books and explain which books are authoritative for which type of question.

### `references/options-volatility.md`

Purpose:
How to use the options books for:

- IV logic
- volatility smile/skew
- greeks interaction
- strike selection
- adjustment heuristics

### `references/strategy-construction.md`

Purpose:
How to derive:

- candidate structures
- entry rules
- exit rules
- risk limits
- invalidation logic

### `references/quant-research.md`

Purpose:
How to use the quant books for:

- feature design
- labeling
- validation
- anti-overfitting
- walk-forward testing

### `references/implementation-rules.md`

Purpose:
Guardrails for converting book ideas into production code.

Include rules like:

- do not replace live data with theory
- do not invent unavailable inputs
- do not hide missing data with silent defaults
- always add tests for new theory-driven logic
- always state fallback behavior explicitly

## Recommended Scripts

### `scripts/build_book_catalog.py`

Purpose:

- scan `book/`
- detect all book folders
- read `manifest.json`
- generate `knowledge/books/catalog.json`
- generate `knowledge/books/topic-map.json`

### `scripts/search_book_refs.py`

Purpose:

- keyword search across `doc.md`, `text.md`, `manifest.json`
- return ranked matches by:
  - book
  - file
  - heading
  - line range

### `scripts/extract_book_context.py`

Purpose:

- given `book_id + topic`
- return a compact context pack:
  - source book
  - matching section
  - relevant summary text
  - linked image paths if relevant

This is better than loading whole markdown files.

## Recommended Retrieval Rules

When Codex works on a strategy or options-analysis request:

1. Search `knowledge/books/topic-map.json` first.
2. Use `manifest.json` to understand structure.
3. Prefer `doc.md` for summaries.
4. Use `text.md` only for narrow supporting sections.
5. Use `assets/images/` only when a figure materially improves interpretation.
6. Do not load raw PDF unless extracted text is missing or obviously broken.

## How the Skill Should Behave During Coding

When the user asks for code changes, the skill should force this response pattern internally:

1. What does the current code do?
2. What does the book suggest?
3. Are they actually in conflict?
4. Is the book concept implementable with available data?
5. What is the minimal safe code change?
6. What tests prove the change?

That avoids "book-driven hallucinated refactors".

## How the Skill Should Behave During Analysis

When the user asks for analysis, the skill should produce output like:

```text
Theory source:
- Natenberg: volatility and greeks framing
- Sinclair: trade construction and expectancy

Codebase reality:
- current module uses IV Rank when available
- current fallback uses IV/HV ratio

Conclusion:
- recommendation should stay neutral when IV Rank is missing
- avoid fake 50% defaults

Implementation impact:
- strategy recommendation ranking
- report summary wording
- tests for missing-IV paths
```

## Use Images Carefully

`assets/images/` should not be loaded by default.

Only use them when:

- a figure explains a payoff shape
- a surface/skew chart clarifies volatility behavior
- a table is needed to compare strategy structures

Otherwise they waste context.

## Proposed Metadata Design

For each `manifest.json`, add or standardize these fields if missing:

```json
{
  "book_id": "",
  "title": "",
  "author": "",
  "edition": "",
  "year": "",
  "domain": "options|volatility|quant|ml|risk",
  "topics": [],
  "chapter_map": [],
  "primary_use_cases": [],
  "implementation_use_cases": [],
  "do_not_use_for": []
}
```

This is what makes retrieval reliable.

## Production Guardrails

This matters most.

The skill must explicitly forbid:

- treating book claims as current market truth
- using book text to override live quotes
- changing pricing logic without test coverage
- changing risk logic without stating assumptions
- silently introducing constants that are not in code or data

## Best Practical Architecture For Your Project

For your repo, the best design is:

1. Keep `book/` untouched as the content library.
2. Add a generated `knowledge/books/` index.
3. Create one top-level skill:
   - `options-quant-book-research`
4. Put the retrieval logic in scripts, not in SKILL.md prose.
5. Use the skill only for:
   - research-backed coding
   - strategy review
   - theory/code consistency checks
6. Keep live execution and market-data modules independent from the books.

## Minimal First Version

If you want the fastest workable version, build only this first:

```text
skill:
  options-quant-book-research/
    SKILL.md
    references/book-selection.md
    references/implementation-rules.md
    scripts/build_book_catalog.py
    scripts/search_book_refs.py
```

And generate:

```text
knowledge/books/catalog.json
knowledge/books/topic-map.json
```

This is enough to start using the books safely.

## Recommended Phase Plan

### Phase 1

Build indexing and retrieval only.

Deliverables:

- book catalog
- topic map
- one research skill

### Phase 2

Add domain references and better manifests.

Deliverables:

- options-volatility reference
- strategy-construction reference
- quant-research reference

### Phase 3

Add codebase-aware mappings.

Example:

```json
{
  "topic": "iv-rank-fallback",
  "books": [
    "natenberg-option-volatility-pricing",
    "sinclair-positional-option-trading"
  ],
  "repo_modules": [
    "calculation_layer/strategy_recommendation.py",
    "output_layer/report_generator.py"
  ]
}
```

This lets the skill jump from theory to exact files.

### Phase 4

Add review automation.

Examples:

- "check whether this strategy implementation violates any documented book rule"
- "compare current ranking logic against volatility-trading principles"

## My Recommendation

Do not create one skill per book first.

Start with:

- one orchestration skill
- one generated knowledge index
- a small set of domain references

Then, if usage becomes heavy, split into:

- `options-volatility-research`
- `options-strategy-design`
- `quant-validation-research`

That split is useful only after you have real usage patterns.

## Suggested Next Step

The next practical step is:

1. create the skill skeleton
2. generate the book catalog from `book/`
3. add topic maps for the options and quant books
4. test the skill on three real tasks:
   - review strategy recommendation logic
   - review IV fallback logic
   - design a volatility strategy module from references

## If You Want Me To Build It

I can do this in the next step as an implementation task:

1. create the actual skill folder
2. write `SKILL.md`
3. add `references/`
4. add catalog/search scripts
5. generate the first `knowledge/books/*.json`

That would turn this plan into a working local skill, not just a design.
