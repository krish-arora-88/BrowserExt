**Verdict:** the layout is sound, so don't restructure it. The gaps are in what the numbers will mean when you show them.

**Change**

- **One source of truth.** Make `incidents/*.json` the only files anyone edits and `golden.csv` a generated view, with a test that fails if the two differ. For the business, export .xlsx, since multi-line email cells tend to break when a CSV is opened in Excel.
- **Freeze the input at the right moment.** The agent should see only what ServiceNow had sent before the humans decided. Check that no `in_*` field carries text from the MIMT/1LOD/2LOD thread, which would leak the answer. Where an incident has several emails, record which one is the snapshot.
- **Move `expected.csv`** to something like `data/parser/`. Add one test that parser output on `cases/` equals the stored `in_*` values, so a parser change can't silently alter agent inputs.

**Add**

- **Assessment provenance.** As the draft fields already have: was each Q1–Q4 answer stated by a human or inferred by you? Score Q1–Q4 only where stated, and the final reportable decision everywhere.
- **`decided_by: rule | model`.** Location and P1 are fixed rules in your design, so those incidents come out right without the model. Report model-decided accuracy separately, or the headline is inflated.
- **Coverage and a locked holdout.** Only the 47 incidents with input are runnable, so put N beside every metric. Backfill the other 30 from the xlsx notification sheet where possible, tagged by `input_source`. Set aside about 15, stratified by reportable, that you never tune prompts on; that is the number you share.
- **Business sign-off on the labels**, especially the hand-typed ones. Until then it is a draft set, not a golden one.

**Metrics**

- **Assessment:** confusion matrix and recall on reportable (a missed report is the costly error), next to an "always reportable" baseline. At n=47, 90% accuracy carries roughly ±9 points, so say that.
- **Drafts:** exact match on the 7 factual fields and similarity on the 6 prose fields, reported per field.
- **Human baseline:** how close MIMT's first draft was to the final approved one. That gives a score like 0.8 something to be compared against.
- **Facts the input lacked:** flag gold fields that contain them (root cause, often). The agent should write TBC there and not be penalised.

**Debugging**

- Each run writes one row per incident per field: expected, got, pass/fail and the model's explanation, tagged with prompt version and commit.
- Three commands: run one incident, show failures only, and diff two runs to see which incidents flipped.

Want me to turn this into Devin-ready tickets in order?
