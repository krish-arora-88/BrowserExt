Option 1 (Delete live → remove doc), with the rule made explicit:
- Live version = the accepted version if one exists; otherwise v1 if v1 still exists; otherwise none.
- Deleting the live version removes the correction doc. Nothing is re-synced automatically. Remaining versions stay not-live until someone accepts one.
- Deleting a non-live version never touches the doc.
- Return the live version (or none) in the feedback list response as a derived field, no schema change, so the UI can show "not live, needs acceptance".
- If deletes are already audited somewhere, record who deleted and when. If not, tell me and don't add it.
