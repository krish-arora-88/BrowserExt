Option 1 (Remove the correction doc), with these rules:
- Accepting a Correct version deletes the live correction doc, and the message counts as resolved with no correction live.
- A Correct version never creates or syncs a correction doc, on submit or on accept.
- Deleting an accepted Correct version later does not re-sync any other version. Remaining versions stay not-live until someone accepts one.
- The derived "live version" field must reflect the correction doc that actually exists (which version, or none), not a recomputed guess.
- Tests: accept Correct while a corrected v1 is live removes the doc; delete that accepted Correct version leaves no doc; submitting a Correct v1 alone creates no doc.
