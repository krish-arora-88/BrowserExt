Option 2 (Extend conversations), reusing the existing route and query in backend/routers/feedback.py:
- Add optional query params to GET /feedback/conversations: date_from, date_to, thumbs_down (bool), escalated (bool), reviewed (bool, based on the feedback count the list already computes), limit, offset.
- With no params, behaviour and response shape stay exactly as today.
- No new route, no new service function if the existing one can take the filters. Extend the existing tests in tests/test_feedback_router.py.
- Return the total count for pagination only if it fits the existing response without breaking current callers. If it doesn't, tell me first.
