Replace the plain Markdown editor on the Admin Portal KB review screen with MDXEditor (@mdxeditor/editor). Reviewers are non-technical and must never need to type Markdown syntax.

SCOPE
- Frontend only. The editor loads the existing content.md string and saves a Markdown string through the existing save call. No backend, chunking or storage changes.
- Check the MDXEditor docs first and use its built-in plugins, no custom code where a plugin exists:
  - toolbar: block type (Paragraph, Heading 1/2/3), bold, italic, bullet list, numbered list, link, table
  - headings, lists, link, table plugins to match the toolbar
  - frontmatter plugin, so the YAML block is edited separately from the body
  - diff/source plugin, with the diff comparing against the Markdown as loaded
- Do not enable anything Markdown can't store (images, JSX, code sandboxes).
- No other new dependencies, no new abstractions.

VERIFY BEFORE YOU FINISH
1. Open a KB document that has a table. Save with no edits. Show me the diff of content.md before and after.
2. Run tests/test_chunking.py against the saved output of that document and confirm heading and chunk counts match the original.
3. If either check shows lost content or changed headings, stop and tell me. Do not work around it.

Keep the change small. Tell me which files you touched and why, one line each.
