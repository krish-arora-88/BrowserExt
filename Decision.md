Option 1 (EIMO review route only), with these rules:
- Unmask only on GET /feedback/conversations/{id}/history, and only when the server-side session says the user is EIMO (from their AD groups, never from a client-sent value).
- Any other role on that route gets the masked version, same as today.
- User-facing history and chat routes are unchanged.
- Mark unmasked messages in the response so the UI can label them "Draft, not shown to the employee". Use an existing field if one fits; if it needs a new one, tell me first.
- Tests: EIMO sees the draft, non-EIMO sees the mask, user-facing history still masks.
- Keep the unmask check in one place so it can be turned off in one line if Q10 is answered differently.
