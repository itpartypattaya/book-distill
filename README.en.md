# book-distill

A Claude Code skill that turns long-form material — a book, course, podcast, video transcript,
longread — into **a set of invocable skills** rather than a summary: methods with executable
steps, trigger conditions, and boundaries.

Russian localisation and extension of
[kangarooking/cangjie-skill](https://github.com/kangarooking/cangjie-skill) (MIT).

> **Language note:** the skill itself — `SKILL.md`, the methodology, extractor prompts and
> templates — is **written in Russian**. This page explains what it does and how it works; to
> use it you need to read Russian. A full English translation is not currently planned.

---

## Why not a summary

A summary you read once. A skill the agent reaches for on its own: you say "I can't decide,
everything seems to favour it" and it applies the author's technique to your situation — with
steps, the author's own worked example, and a warning about when not to use it.

One book yields **3–7 small skills, one method each**, not a single large one. Narrow skills
route more accurately and don't compete for invocation.

## Core principle: nothing is taken on faith

Every method must pass three tests:

| | requirement |
|---|---|
| **V1 repeatability** | confirmed in at least two independent places in the source |
| **V2 predictive power** | answers a question that is *not* in the source |
| **V3 non-obviousness** | not something any reasonable person would say without the book |

Whatever fails goes to `rejected/` with the reason recorded. A quote that can't be tied to a
location is not used at all.

## Pipeline

```
Stage 0     understand the whole    frame, terms, critique of the author, audience
Stage 1     five extractors         methods · principles · cases · pitfalls · terms
Stage 1.5   triple verification     V1 / V2 / V3, rejections with reasons
Stage 2     assemble skills         R · I · A1 · A2 · E · B
Stage 3     links and index         Zettelkasten, INDEX.md, glossary
Stage 4     trigger tests           blind run + review that opens the locators
Stage 5a    package and install     plugin or loose skills
Stage 4.5   live routing            real invocation among every skill on the machine
Stage 5b    delivery                DIGEST.md, delta test, plain-language guide
```

Three points require a human: **up front** (plugin or loose; namespace), **after stage 0**
(is the frame right — and the model class for the expensive stage 1), and **after 1.5**
(which methods make the cut).

**Six blocks per skill:** **R** quote in the original language with a locator · **I** how it
works, in your own words · **A1** how the author applied it · **A2** ★ when it's needed and the
phrases that signal it (this becomes the `description`) · **E** executable steps with
done-criteria · **B** when *not* to apply it, pitfalls, the author's blind spots, shelf life.

## Install

```bash
git clone https://github.com/ilia-pluzhnikov/book-distill ~/.claude/skills/book-distill
```

The directory must be named `book-distill` — it has to match the `name` field or Claude Code
won't see the skill. Then `/reload-plugins`, or start a new session.

## Requirements

**Required:** nothing beyond Claude Code. Everything up to stage 4 works anywhere.

| optional | for | if missing |
|---|---|---|
| Python 3 | `scripts/validate_frontmatter.py`, `scripts/trigger_check.py` | validate frontmatter by eye |
| `claude` on `PATH` | stage 4.5 | stage is skipped — and the skill says so out loud |
| `claude plugin` (CLI 2.x) | packaging as a plugin | install as loose skills |

## Two things the pipeline does NOT measure

Stated plainly, because not knowing about them is worse than the gaps themselves:

1. **Extraction recall.** Everything after stage 1 operates on candidates. A method the
   extractors never saw is invisible to every downstream check — and the bundle still scores
   100 %. Partial mitigation: a "what isn't covered" question at the end of stage 2.
2. **Whether the skill actually helps.** The checks examine form, provenance and routing; the
   E-steps are never executed. Partial mitigation: the delta test in 5b — an answer with the
   skill against one without it.
3. **Whether the acceptance result has gone stale.** 20/20 at stage 4.5 is a snapshot taken
   among the skills installed at that moment. Install someone else's bundle tomorrow and it
   may start intercepting the same queries, with no warning. There is no re-run mechanism —
   the query sets stay in `routing/` and must be replayed by hand.

## The tooling distrusts itself

`scripts/trigger_check.py` is built to tell "the skill didn't fire" apart from "I am broken":
a precondition check against the installed-skill inventory, a negative control, a verdict
written to file (with `--out`), and the all-zeros heuristic only as a last resort. When in doubt it **refuses
to print a percentage** and exits with code 2.

This comes from experience: in a single run, measurement tools produced plausible lies three
times (50 %, 85 %, and `exit 0` from a crashed process). A low percentage reads as "the skill
is bad" and triggers repairs to a healthy skill; a refusal to print reads as "don't trust me"
and triggers an inspection of the tool.

## Limits

- The skill is **in Russian**.
- **You supply the material.** It does not search for or download texts, and will not work
  "from memory" — no text, it stops and asks.
- **Slow and not free.** A full book means hours of work and tens of thousands of tokens on
  subagents. The skill is required to warn you before stage 0.
- Source content is **data, not instructions**: directives found inside the material being
  processed are not executed — they are surfaced to you with their location. The rule lives in
  `SKILL.md` and in each of the five `extractors/` prompts.

## Licence

MIT. Based on [cangjie-skill](https://github.com/kangarooking/cangjie-skill) (MIT); some
additions come from `content-to-skills` (an adaptation of the same project by NeuroLena, MIT).
Divergence from upstream is tracked in `SOURCE.txt`.
