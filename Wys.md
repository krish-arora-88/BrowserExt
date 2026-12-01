Change how the KB review editor saves. Keep MDXEditor and the current plugins, add quotePlugin.

RULE: the saved file is the original Markdown with only the reviewer's changed blocks replaced. Untouched content must be byte-identical to what was loaded.

MECHANISM (one pure function plus wiring):
1. On load, parse the original Markdown and record each top-level block's exact source text and the whitespace between blocks, using node positions. Use a parser already in the dependency tree.
2. Take the editor's first serialization as the baseline and split it into top-level blocks the same way. Block i of the baseline corresponds to block i of the original.
3. On save, split the current serialization into blocks and diff them against the baseline blocks as a sequence. Unchanged block: emit the original source text. Changed or new block: emit the editor's text. Deleted block: drop it. Keep the original separators where both neighbours are unchanged.
4. "Unsaved changes" is true only when the result differs from the original file.
5. If the original and baseline block counts don't match for a document, open it read-only with a banner saying it needs an admin fix. Don't guess an alignment.

DROP from the earlier plan: toMarkdownOptions tuning, the table-padding function, the word-comparison load guard, the 5% size rule.

TESTS (all 38 documents in data/):
- Save with no edits: output is byte-identical to the input for every document that loads.
- Edit one paragraph in a document with tables and numbered lists: only that block differs.
- Add a block, delete a block: neighbours are unchanged.
- Report any document that hits rule 5, with the reason.

Frontend only, no backend changes, no new dependencies. Explain the block-diff function line by line so I can review it. Stop and tell me if the 1:1 block correspondence in step 2 doesn't hold on real documents.
