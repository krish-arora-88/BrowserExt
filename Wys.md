Close these, in order. Frontend only.

1. DEPENDENCIES. Declare the five mdast-util-* and micromark-extension-* packages that kbBlocks.ts imports in package.json, pinned to the versions already installed. No version changes.

2. DIFF VIEW. Set the diff baseline to the editor's first serialization, so the diff shows only the reviewer's edits and no formatting noise.

3. FRONTMATTER GUARD. Before saving, if the original had frontmatter and the merged output doesn't start with it, block the save and show an error. Add a unit test.

4. NUMBERING WARNING. At load, compare each original block with its baseline block as word-and-numeral sequences, as you did in testing. If any block differs, show a warning banner: editing those lists will renumber them, and the document needs an admin fix. Keep the document editable. It should fire on EIM 001, EIM FAQs and the System Navigation Guide only.

5. MORE UNIT TESTS for mergeBlocks: two identical blocks with an edit next to one of them, edits to two adjacent blocks, an edit to the first block, an edit to the last block.

6. SOURCE DEFECTS. Give me one table: document, defect, exact lines, proposed fix. Cover 204 External Regulatory Issues, the three numbering documents, the pseudo-tables in 72527 and 73013, and the page-header lines in EIM FAQs. Don't apply the fixes.

Re-run the 38-document check and the unit tests, and report.
