# NexaAI

A banking support agent built with LangGraph. It decides, per message, whether to
answer from policy documents, call a core-banking tool, ask for a missing ID, or hand the
case to a person, and it streams a reply grounded in that evidence.

The bank is fictional: 30 accounts, their cards, transactions, KYC records and cases live in
`support-agent-data/mock_db`, and nine policy documents plus past resolved tickets form the
knowledge base.

```text
"Block the card ending 4521 on ACC-1007, I lost it"

guard        pass                       ~0.03 ms, no LLM
classifier   card → call_tool           report_lost_stolen, card_last4=4521, account_id=ACC-1007
tool         CRD-7007 blocked           case CASE-LS-4521
generator    "Card ending 4521 has been reported lost and blocked. Your case reference is …"
```

## How a request flows

```mermaid
flowchart LR
    UI[Next.js chat] -->|/api/chat proxy| API[FastAPI /chat]
    API --> RL{Redis<br/>5 req / 60 s}
    RL --> G[guard<br/>regex, PII mask]
    G -->|blocked| GEN
    G --> C[classifier<br/>1 LLM call]
    C -->|retrieve| R[retriever<br/>Qdrant + BM25]
    C -->|call_tool| T[tool<br/>20 operations]
    T -->|more to do| P[planner<br/>reads the result]
    P -->|next tool, max 4| T
    P -->|done| GEN
    C -->|clarify · escalate · respond| GEN
    R --> GEN[generator<br/>streamed]
    T --> GEN
```

1. **Rate limit.** Redis `INCR` + `EXPIRE`, fixed window, keyed by thread (IP if none). Returns
   429 with `Retry-After`. If Redis is down the limiter lets requests through.
2. **Guard** (`agents/nodes/guard_node.py`). Masks PII and rewrites IDs to one format
   ("acc- 1012", "account 1012" → `ACC-1012`). Then it blocks two things with regex: prompt
   injection, and clearly off-topic requests (poems, jokes, weather, code) that carry no banking
   signal. Everything else goes to the classifier, which sees the conversation history.
   Regex only, so it costs no tokens and takes microseconds.

   The guard used to be an allowlist of banking keywords, and that broke real conversations:
   "what can you do" and a short reply like "water ?" to the bot's own question were blocked.
   A denylist plus an `out_of_scope` action in the classifier handles both, and still declines
   "how do I bake a cake".
3. **Classifier** (`agents/nodes/unified_node.py`). One structured-output call returns
   category, action, tool, a second tool if the message asks two things, and every ID in the
   message. Regex fills any ID the model missed.
4. **Router.** A plain function on `state["action"]`; the edges are fixed in code, so the model
   picks a branch but cannot invent one.
5. **Tool or retriever.** Tools validate IDs and ask instead of guessing (two cards ending in
   4521 → "which account?"). Policy questions go to the hybrid retriever.
6. **Planner (the agent loop).** When a message needs more than one tool, the planner reads the
   results so far and picks the next tool, or stops. "Why did TXN-9025 fail, open a dispute, then
   tell me the balance" runs three tools, and the account for the balance comes from the
   transaction itself. A one-tool question skips this step and costs no extra LLM call.
7. **Generator.** Answers only from the tool result or retrieved documents and streams tokens.

`graph.prepare()` runs steps 2–6 and stops before the generator (`interrupt_before`). The API
puts that decision in `X-Agent-*` response headers, then streams the answer. That is how the
UI shows which tool ran before the first word arrives.

## Design decisions

**One classifier call instead of two.** Intent and entity extraction used to be separate
calls. Merging them into one Pydantic schema removes a full round trip, 350–1000 ms depending
on the provider. `tool_name` is a `Literal` of the 20 real tools, so structured output cannot
return a tool that does not exist.

**Hybrid retrieval, 0.5 / 0.5.** Dense search (OpenAI `text-embedding-3-small`, 1536-d, in
Qdrant) matches meaning: "money got deducted but not received" → failed-transaction policy.
BM25 matches exact terms the embeddings blur: NEFT, IFSC, RTGS, cheque. LangChain's
`EnsembleRetriever` fuses the two rankings with Reciprocal Rank Fusion. BM25 uses a
lowercasing tokenizer; the library default splits on spaces only, so "Charges" never matched
"charges".

**Rules where rules are enough.** Injection checks, PII masking, routing and ID validation are
deterministic and unit-tested. The model handles what rules cannot: understanding the
question and writing the answer.

**Memory per conversation.** A LangGraph checkpointer keyed by `thread_id`. Each turn carries
the last account, card, case and transaction IDs forward, so "block my card" after a balance
check on ACC-1001 needs no repetition. Demo writes (a blocked card, a new case) are copied per
conversation, so one visitor never sees another's changes.

**The model picks the step, code sets the limits.** In the loop (`agents/nodes/planner_node.py`)
code allows at most 4 tools per message and never the same call twice. An ID is accepted only if
it appears in the message, the session or an earlier result. A card is blocked or a dispute opened
only if the customer asked for it. A rejected step falls back to keyword rules.

## Failure handling

| What fails | What the user gets |
|---|---|
| Classifier LLM (e.g. Groq "Failed to generate JSON") | Keyword router picks the tool; IDs still come from regex |
| Planner LLM | Keyword rules run the remaining asks; a conditional action ("if eligible, open a dispute") is skipped, not guessed |
| Generator LLM | Answer built from the tool result or top document |
| Generator writes a tool request instead of a reply | First 40 characters are checked; JSON / "Action:" is dropped and replaced as above |
| Qdrant | BM25-only retrieval; `/health` reports `"retrieval": "bm25"` |
| Redis | Rate limiter fails open |
| Unknown account | "This demo has accounts ACC-1001 to ACC-1030" |

Each row has a test that runs the graph with the dependency broken.

## Safety

- **PII masking** (`agents/pii.py`) runs at the graph's entry, before any prompt, log line,
  checkpoint or Langfuse trace. Card numbers keep their last 4 digits (tools need them);
  Aadhaar, mobile, account numbers, PAN and email are masked; OTP, PIN, CVV and password values
  are replaced with `[REDACTED]`. `ACC-1001`, `TXN-9025` and "card ending 4521" are left alone.
- **Prompt injection**: pattern list in the guard, plus tools that only accept validated IDs.
- **Grounding**: the generator prompt forbids figures not present in the tool result or
  documents, and it never prints a full card number.

## Evaluation

`tests/evaluate_quality.py` runs the agent on `tests/eval_dataset.json` (15 cases across seven
categories and five actions, one of them multi-turn) and scores it with DeepEval, using an LLM
judge.

| Metric | Score | Scope |
|---|---|---|
| Answer Relevancy | 0.88 | all answered cases |
| Hallucination | 0.89 | all answered cases |
| Contextual Precision | 1.00 | retrieval cases only |

It also reports node-level accuracy (category, action and tool against the expected labels).
Guard refusals, if any, are excluded from relevancy scoring, since a correct refusal is
irrelevant to the question by design.

### Multi-step requests

`python -m tests.eval_multistep` runs 10 requests, 9 of them needing two or three tools, and
checks that exactly the right tools ran.

| Version | Requests fully done |
|---|---|
| Before the loop (one tool, sometimes two) | 2 / 10 |
| With the loop | 10 / 10 |

Both numbers use the rule paths only, with no LLM, so they are repeatable. The loop was built
against these same requests, so 10 / 10 shows it works, not how it does on unseen ones. Add
`--llm` to run the real models.

## Tests

```bash
.venv/bin/python -m pytest tests -q     # 108 tests, no API keys needed
```

They cover routing, multi-turn memory, PII masking, rate limiting, demo isolation, the
fallback paths above, the reply-leak guard, BM25 tokenisation and ID extraction (the "1007"
inside `ACC-1007` is not a card's last four).

`tests/test_robustness.py` runs the full graph with both LLMs broken on purpose and asks the
same things in 50+ ways: IDs written five different ways, Hinglish, short follow-ups, questions
about the bot itself, off-topic requests, injection attempts, and real banking questions that
contain trigger words ("I paid for a movie ticket and was charged twice").

## Run it

```bash
cp .env.example .env                      # OPENAI_API_KEY, optional GROQ_API_KEY, QDRANT_URL, REDIS_URL
docker compose up --build -d              # API on :8000, Redis, Qdrant
cd web && npm install && BACKEND_API_URL=http://localhost:8000 npm run dev
```

Without Docker: start Redis and Qdrant yourself, then
`uvicorn app.api:app --port 8000`. `GET /health` shows the retrieval mode and both models.
Set `LANGFUSE_ENABLED=true` with Langfuse keys to trace every node.

Pushing to `main` deploys the API to EC2 (`.github/workflows/deploy.yml`); the job fails if
`/health` does not come up.

## Layout

```text
app/
  api.py                  FastAPI app: startup wiring, /chat, /health
  agents/
    graph.py              StateGraph, prepare/stream split, reply-leak guard
    fallback_answer.py    answer built from tool/doc data when the LLM is down
    state.py              Agentstate
    pii.py                regex PII masking
    nodes/                guard, unified classifier, rule fallback, retriever, tool, planner, generator
    tools/                account, card, transaction, kyc, ticket, user (mock core banking)
  rag/                    loader, chunker (500 / 100), embeddings, Qdrant sync, BM25, retriever
  prompts/                classifier and generator prompts
  middleware/             Redis rate limiter
web/                      Next.js 16 site and chat client
support-agent-data/       mock database and knowledge base
tests/                    pytest suite and the DeepEval script
```

## Limitations

- Memory is in-process (`MemorySaver`): lost on restart and not shared across workers. A
  Redis or Postgres checkpointer is a drop-in replacement.
- The rate limit is keyed on a client-supplied `thread_id`; a real deployment keys it on the
  authenticated user and IP.
- No authentication; the data is mock and the bank is fictional.
- Regex PII masking catches structured identifiers, not names or addresses in free text.
- The eval set is small (15 cases). Contextual Precision of 1.00 holds for this knowledge
  base, not in general.
