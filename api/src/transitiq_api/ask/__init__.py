"""Ask TransitIQ (Phase 11, D-040): plain-English questions about the public gold tables.

catalog    the tables and columns the model may use, and the prompt that describes them
sqlcheck   one read-only SELECT over those tables, or a clear refusal
model      Gemini through its OpenAI-compatible endpoint (any chat model with the same API)
readonly   the read-only Postgres role: creation, a safety check, and running a query
agent      question -> SQL -> rows -> a short answer, with one repair attempt
evaluate   the evaluation set: run it, compare with reference SQL, report accuracy
"""
