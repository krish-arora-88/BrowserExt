3. Yes, call the RAG service in-process, same code path as chat. No HTTP, no API key.
   - Embeddings: use the app's existing Lumina embedding client. First check whether REGRESSION_EMBEDDING_MODEL is the same model the app uses. If it differs, stop and tell me, because the 0.75 threshold was set on that model.
   - KPIs: don't hide test sessions, don't create them. Each question runs with no history and writes no session or message rows. Only the run and its results are stored. If the service can't answer without a session, tell me before adding any flag.
   - A run takes minutes, so the endpoint starts it as a background task and returns a run id. Store a status (running, completed, failed). Refuse a new run while one is running. Treat a run stuck in running past a timeout as failed.

4. (a) Run now only. No in-app scheduler, never (b). Make the run endpoint callable with the existing API key so an OpenShift CronJob can call it later with no code change. Hide "next run" until the cadence (Q7) is decided.

5. One idempotent seed script that reads golden_qa.json and inserts only rows whose id isn't already in the table. Table definition goes wherever the other tables are defined. After seeding, the database is the source of truth. Leave the JSON and the test harness untouched.

6. Agreed. Two constants in config.py: per-question cut-off 0.75 (same value as the harness) and average target 0.90. No other thresholds.

7. Leave delete out, it isn't on the slide. But each run result must store its own copy of the question, the golden answer, the chatbot's answer and the score, so editing a question later never changes past runs.
