Don't pick A, B or C yet. Do these in order and stop after the report.

1. CONTENT CHECK (the blocker). For all 38 documents in data/, compare before and after the editor round trip as plain word sequences: strip Markdown punctuation and whitespace, then diff the words. Report per document: words lost, words added, heading count before/after. For 72527, 73013 and EIM FAQs, show me exactly which table lines disappeared and where their text went.

2. LOAD CHECK. Enable quotePlugin. Report which of the 38 documents load in rich-text mode and which fail, with the failing syntax for each.

3. REDUCE THE REWRITE. Check the MDXEditor docs for toMarkdownOptions. If it exists, set bullet, emphasis, strong and ordered-list markers to match what our extractors emit, and turn off table cell padding and pipe alignment if the table plugin allows it. Re-run step 1 and report the byte size and diff line count for the ICFR Job Aid before and after this change.

4. DIFF BASELINE. Make the diff view compare against the editor's own first serialization at load, not the raw file, so reviewers see only their own edits.

Pass criteria: zero words lost, heading counts equal, all 38 documents load. Chunk counts are reported for information only, not pass/fail.

If any document loses words, stop and show me. Frontend only, no backend changes, no new dependencies.
