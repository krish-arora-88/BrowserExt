Continue, in this order. Stop and report after step 1 if it can't be fixed.

1. NUMBERING (blocker). Build a minimal repro: a 3-line Markdown file with a list starting at 39, and one with two separate lists. Find where the number changes: Markdown import, the editor's internal list handling, or export. Check whether a newer @mdxeditor/editor version or a config option fixes it. If it does, apply it. If it needs custom code beyond about 10 lines, stop and tell me what you found.

2. LOADING. Enable quotePlugin. Confirm all 38 documents load.

3. STYLE. Set toMarkdownOptions to match what our extractors emit (bullet, emphasis, strong, ordered-list marker).

4. TABLE PADDING. If the table plugin has an option to turn off cell padding and pipe alignment, use it. If not, add one small function applied to the editor output before save: on lines that are table rows, collapse runs of spaces to one and shorten separator dashes to ---. Nothing else.

5. DIRTY STATE AND DIFF. Store the editor's first serialization at load as the baseline. "Unsaved changes" is true only when current Markdown differs from that baseline, not when onChange fires. Use the same baseline for the diff view.

6. RE-RUN the 38-document round trip. Pass criteria:
   - zero words and zero numerals changed
   - heading counts equal
   - all 38 load
   - no document marked unsaved without an edit
   - no file grows more than 5%
   Report failures per document.

Do not try to repair the pseudo-tables in 72527 and 73013 or the page-header lines in EIM FAQs. List them at the end as source defects.

Frontend only, no backend changes, no new dependencies.
