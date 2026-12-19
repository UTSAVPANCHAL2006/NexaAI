# NexaBank AI — Intelligent Customer Support Agent

[![Python 3.12](https://img.shields.io/badge/Python-3.12-blue.svg)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115-green.svg)](https://fastapi.tiangolo.com/)
[![LangGraph](https://img.shields.io/badge/LangGraph-0.3-orange.svg)](https://langchain-ai.github.io/langgraph/)
[![Qdrant](https://img.shields.io/badge/Qdrant-Cloud-red.svg)](https://qdrant.tech/)
[![Redis](https://img.shields.io/badge/Redis-Stack%207.2-red.svg)](https://redis.io/)
[![Next.js](https://img.shields.io/badge/Next.js-16-black.svg)](https://nextjs.org/)

An enterprise-grade, deterministic agentic support system for retail banking. Powered by **LangGraph state graphs**, **Hybrid RAG (Qdrant + BM25)**, **per-thread LangGraph checkpoint memory**, and **20 mock core-banking operations**.

---

## 1. Project Overview

NexaBank AI is an autonomous, production-oriented customer support engine designed specifically for retail banking institutions. It handles everyday banking customer requests including account balance lookups, emergency card freezes, failed transaction root-cause troubleshooting, KYC verification guidance, dispute ticket creation, and regulatory policy questions (NPCI UPI guidelines, NEFT cutoff timings, RBI chargeback rules).

### Problem Statement
Traditional rule-based banking chatbots are brittle, unable to maintain multi-turn context (e.g., remembering which account was referenced when the user says "block my card"), and prone to failure when complex intent routing is needed. Conversely, naive generative LLM wrappers suffer from hallucinations, high latency, security vulnerabilities (prompt injection), and lack deterministic state control.

### Solution
NexaBank AI solves this with a **deterministic 5-node LangGraph state machine**:
1. **Rule-based Guard Node**: Rejects prompt injections and off-topic messages with whole-word keyword and regex checks — no LLM call.
2. **Unified Classifier + Entity Extractor**: One structured-output call returns intent, urgency, sentiment, the action/tool to run, and every banking ID (`ACC-`, `CRD-`, `TXN-`, `CASE-`, `user_`), with typed regex fallbacks and session reuse.
3. **Hybrid RAG Retriever**: 1536-d OpenAI `text-embedding-3-small` vectors in Qdrant plus BM25 keyword search (0.5 / 0.5 ensemble). Falls back to BM25-only if Qdrant is unreachable.
4. **Core-Banking Tool Node**: 20 read and write operations across 6 domains, with clarification when an ID is missing or ambiguous.
5. **Grounded Generator**: Prompted to answer only from tool results or retrieved documents and to show cards by last 4 digits; streams token by token.

---

## 2. Main Features

- **Multi-Turn Context Persistence**: Backed by a LangGraph `MemorySaver` checkpoint per `thread_id` (in-process). Follow-up phrases like *"What about its recent transactions?"* or *"Block that card"* resolve automatically.
- **Deterministic Prompt Injection Guard**: Pattern-based security shield intercepting adversarial inputs without calling the LLM.
- **Hybrid Vector + Keyword Search**: Dense semantic search combined with sparse lexical search to reliably retrieve exact banking clauses, fees, and past resolved cases.
- **20 Banking Operations**:
  - **Account Tools**: Balance inquiry, account details, recent transactions, spending summary.
  - **Card Tools**: Card status lookup, emergency card freeze, report lost/stolen, replacement order.
  - **Transaction Tools**: Transaction status, failure diagnostics, pending transfer tracking, duplicate check.
  - **KYC Tools**: Verification status, missing document checklist, customer tier lookup.
  - **Dispute & Case Tools**: Case status check, past resolved case lookup, customer dispute creation.
  - **User Tools**: Customer profile retrieval.
- **Token Streaming HTTP API**: FastAPI endpoint streaming text chunks directly to clients, with the agent's routing decision in `X-Agent-*` response headers (guard, action, category, tool, retrieved sources).
- **Fixed-Window Rate Limiting**: Redis middleware limiting requests to 5 per 60 seconds per thread or IP (fails open if Redis is down).
- **Comprehensive Quality Evaluation**: DeepEval evaluation suite measuring Answer Relevancy, Hallucination, and Contextual Precision with an LLM Judge.

---

## 3. Technology Stack

| Layer | Technologies |
|---|---|
| **Frontend Clients** | • Next.js 16 (React 19, TypeScript, Framer Motion)<br>• Streamlit 1.x (Alternative Python UI) |
| **Backend API** | • FastAPI 0.115<br>• Uvicorn ASGI Server<br>• Starlette Middleware |
| **Agent Framework** | • LangGraph 0.3 (StateGraph, Conditional Edges)<br>• LangChain Core / Community |
| **Vector Database & Search** | • Qdrant Cloud or local (Cosine Similarity, 1536-D)<br>• Rank-BM25 (Sparse lexical search)<br>• LangChain EnsembleRetriever (0.5 / 0.5 weights) |
| **Embedding Model** | • OpenAI `text-embedding-3-small` (1536-D) |
| **LLM Engine** | • OpenAI `gpt-4o-mini` (Structured Outputs & Grounded Generation) |
| **State Memory & Checkpointing** | • LangGraph `MemorySaver` (per-thread, in-process)<br>• Redis for rate limiting |
| **Testing & Evaluation** | • Pytest (Unit & Integration tests)<br>• DeepEval (LLM evaluation metrics) |
| **Observability & Tracing** | • Langfuse (Optional distributed tracing) |
| **Infrastructure** | • Docker & Docker Compose |

---

## 4. Architecture Diagram

```mermaid
flowchart TD
    User([Customer / Web UI]) -->|POST /chat| API[FastAPI :8000]
    API -->|rate limit 5 req / 60 s| Redis[(Redis)]
    API -->|prepare| Graph

    subgraph Graph [LangGraph state machine]
        START([START]) --> Guard[Guard\nrules, no LLM]
        Guard -->|pass| Classify[Unified classifier\nintent + IDs, 1 LLM call]
        Guard -->|blocked| Generator
        Classify -->|retrieve| Retriever[Retriever\nQdrant + BM25]
        Classify -->|call_tool| Tools[Tool node\n20 banking operations]
        Classify -->|clarify / escalate / respond| Generator
        Retriever --> Generator[Generator\ngrounded, streamed]
        Tools --> Generator
        Generator --> END([END])
    end

    Retriever <--> Qdrant[(Qdrant 1536-d)]
    Tools <--> MockDB[(Mock JSON DB\naccounts, cards, txns, kyc, tickets, users)]
    Graph <--> Memory[(MemorySaver\nper thread_id)]
    API -->|X-Agent-* headers + streamed tokens| User
```

---

## 5. Project Structure

```
.
├── app/
│   ├── agents/
│   │   ├── nodes/
│   │   │   ├── guard_node.py          # Zero-LLM injection & keyword filter
│   │   │   ├── unified_node.py        # One-call intent classification + entity extraction
│   │   │   ├── classify_node.py       # (legacy) separate intent classifier
│   │   │   ├── entity_node.py         # (legacy) separate entity extractor
│   │   │   ├── retriever_node.py      # Qdrant + BM25 hybrid search caller
│   │   │   ├── tool_node.py           # Core-banking tool execution dispatcher
│   │   │   └── generater_node.py      # Grounded LLM generator with PII masking
│   │   ├── tools/
│   │   │   ├── account_tool.py        # Balances, spending & statement tools
│   │   │   ├── card_tool.py           # Card status, freeze & replacement tools
│   │   │   ├── transaction_tool.py    # Status, failure analysis & duplicate checks
│   │   │   ├── kyc_tool.py            # KYC status & missing document tools
│   │   │   ├── ticket_tool.py         # Dispute creation & ticket lookup tools
│   │   │   ├── user_tool.py           # Customer profile tools
│   │   │   └── persist.py             # Opt-in JSON writer (MOCK_DB_PERSIST)
│   │   ├── graph.py                   # StateGraph, prepare/stream split, trace
│   │   ├── router.py                  # Conditional edge router function
│   │   ├── session_context.py         # Multi-turn context serializer
│   │   └── state.py                   # TypedDict Agentstate definition
│   ├── common/
│   │   ├── custom_exception.py        # Centralized exception wrapper
│   │   └── logger.py                  # Standardized logging configuration
│   ├── config/
│   │   └── config.py                  # Environment variables & path constants
│   ├── middleware/
│   │   └── rate_limiter.py            # Sliding-window Redis rate limiting middleware
│   ├── prompts/
│   │   ├── classify_prompt.py         # Intent classification prompt template
│   │   ├── entity_prompt.py           # Entity extraction prompt template
│   │   └── generate_prompt.py         # Grounded generation prompt template
│   ├── rag/
│   │   ├── bm25.py                    # BM25 sparse keyword retriever
│   │   ├── chunk.py                   # Recursive text chunking (500 chars / 100 overlap)
│   │   ├── embedding.py               # BGE-base-en-v1.5 embedding loader
│   │   ├── generate.py                # LangChain generation chain wrapper
│   │   ├── llm.py                     # ChatOpenAI factory with temperature=0
│   │   ├── loader.py                  # Policy markdown & resolved ticket loader
│   │   ├── qdrant.py                  # Qdrant client, collection creation & indexing
│   │   └── retriever.py               # EnsembleRetriever combining dense & BM25
│   ├── schema/
│   │   ├── classify.py                # Pydantic schema for classification output
│   │   └── entity.py                  # Pydantic schema for entity extraction
│   ├── api.py                         # FastAPI backend application & /chat route
│   └── main.py                        # Streamlit chat application
├── support-agent-data/
│   ├── knowledge_base/                # Markdown banking policy documents
│   │   ├── account_security_policy.md
│   │   ├── card_policy.md
│   │   ├── charges_fees_policy.md
│   │   ├── faqs.md
│   │   ├── fraud_dispute_policy.md
│   │   ├── kyc_policy.md
│   │   ├── refund_policy.md
│   │   ├── transaction_policy.md
│   │   ├── upi_policy.md
│   │   └── past_tickets/resolved_tickets.json
│   └── mock_db/                       # Core banking JSON seed databases
│       ├── accounts.json
│       ├── cards.json
│       ├── kyc.json
│       ├── tickets.json
│       ├── transactions.json
│       └── users.json
├── tests/
│   ├── eval_dataset.json              # 50 golden banking test scenarios
│   ├── evaluate_quality.py            # DeepEval LLM judge evaluation script
│   ├── node_eval_results.json         # Per-node accuracy benchmarks
│   └── test_banking_static.py         # Static regression & integration test suite
├── web/                               # Next.js 16 Web Application
│   ├── src/app/                       # App router pages & API proxy
│   └── src/components/                # UI components & Live Chat Copilot
├── docker-compose.yml                 # Multi-container orchestration (Redis, API, UI)
├── Dockerfile                         # Container definition for Python stack
├── requirements.txt                   # Python dependencies
└── README.md                          # Project documentation
```

---

## 6. Setup & Local Development

### Prerequisites
- Python 3.11 or 3.12
- Node.js 18+ (for Next.js web application)
- Docker & Docker Compose
- OpenAI API Key
- Qdrant Cloud Cluster URL & API Key

### Environment Configuration
Copy the example environment file and fill in your API credentials:
```bash
cp .env.example .env
```
Ensure your `.env` contains:
```ini
OPENAI_API_KEY=sk-...
OPENAI_MODEL_NAME=gpt-4o-mini
OPENAI_EVAL_MODEL=gpt-4o-mini

QDRANT_URL=https://your-cluster-id.qdrant.tech:6333
QDRANT_API_KEY=your-qdrant-api-key

REDIS_URL=redis://localhost:6379
LANGFUSE_ENABLED=false
```

### Running with Docker Compose (Recommended)
```bash
docker compose up --build -d
```
Services will be available at:
- **FastAPI Backend**: `http://localhost:8000`
- **FastAPI Health Check**: `http://localhost:8000/health`
- **Streamlit Client**: `http://localhost:8501`
- **RedisInsight UI**: `http://localhost:8001`

### Running Locally without Docker

1. **(Optional) Start Redis and Qdrant**: without Redis the rate limiter is skipped; without Qdrant retrieval runs on BM25 only (see `GET /health`).
   ```bash
   docker compose up -d redis qdrant
   ```

2. **Setup Python Virtual Environment & Install Dependencies**:
   ```bash
   python3 -m venv venv
   source venv/bin/activate
   pip install --upgrade pip
   pip install -r requirements.txt
   ```

3. **Start FastAPI Backend**:
   ```bash
   uvicorn app.api:app --host 0.0.0.0 --port 8000 --reload
   ```

4. **Start Next.js Frontend**:
   ```bash
   cd web
   npm install
   npm run dev -- --port 3001
   ```
   Open `http://localhost:3001` to use the interactive Banking Assistant.

---

## 7. Testing & Quality Evaluation

### 1. Offline Tests (Pytest) — no API keys needed
- `test_banking_static.py`: mock DB integrity, chunking, tool dispatch, user resolution, guard.
- `test_agent_flow.py`: graph streaming calls the LLM exactly once and saves history, real trace + multi-turn card resolution, blocked messages skip the LLM, typed ID regexes, Qdrant re-index of a stale 768-d collection (in-memory Qdrant), BM25 fallback, demo writes stay off disk.
```bash
pytest tests/ -q --ignore=tests/evaluate_quality.py
```

### 2. DeepEval Quality Evaluation (LLM Judge)
Evaluates 50 production queries across Answer Relevancy, Hallucination, and Contextual Precision:
```bash
python tests/evaluate_quality.py
```
Outputs detailed per-node accuracy metrics to `tests/node_eval_results.json`.

---

## 8. Security & Guardrails

- **Zero-LLM Input Screening**: Regex detection of prompt injection patterns (`ignore previous instructions`, `dan mode`, `jailbreak`) before LLM invocation.
- **Regex PII Masking (no LLM)**: `app/agents/pii.py` masks card numbers (last 4 kept), Aadhaar,
  mobile numbers, bank account numbers, PAN, email, and OTP / PIN / CVV / password values. It runs at
  the graph's entry and again in the guard, so the raw value never reaches an LLM prompt, the
  conversation memory, a log line or a Langfuse trace. Demo IDs (`ACC-1001`, `TXN-5001`) and card
  endings ("ending 4521") are left alone. The `X-Agent-Pii` header and the chat trace show what was
  masked. Tests: `tests/test_pii_masking.py`.
- **Output masking**: the generator prompt also forbids printing full card numbers, CVV, PIN or OTP.
- **Fixed-Window Rate Limiter**: 5 requests per 60 seconds per thread (IP if no thread) via Redis
  `INCR` + `EXPIRE` middleware (`app/middleware/rate_limiter.py`). Fails open if Redis is down.
- **Grounded Responses**: The generator is constrained to answer exclusively using tool execution results or retrieved policy documents.

---

### When the LLM provider fails

A provider error (Groq "Failed to generate JSON", timeout, rate limit) never reaches the user:

- **Classifier**: falls back to a deterministic keyword router (`agents/nodes/rule_classifier.py`).
  IDs (account, card last 4, case, transaction) are still extracted by regex.
- **Generator**: if streaming fails, the answer is built from the tool result or the top
  retrieved document, so a balance check still returns the balance.
- `tests/test_llm_fallback.py` runs the graph with a broken LLM to prove it.

## 9. Limitations & Future Improvements

### Current Limitations
- **No customer authentication**: any visitor can query any mock account ID. A real deployment must bind the session to an authenticated customer and authorise every tool call against it.
- **In-process memory**: `MemorySaver` loses conversations on restart and is not shared between workers; use a persistent checkpointer (Postgres/Redis) for multiple replicas.
- **Demo-only isolation**: write actions (block card, open a case) are copied per conversation (`thread_id`) in memory, so visitors never see each other's changes. They are lost on restart; disk writes are opt-in via `MOCK_DB_PERSIST`.
- **Mock DB Layer**: Banking data is stored in local JSON files rather than an ACID-compliant relational database (PostgreSQL).
- **Synchronous Graph Execution**: Guard, classifier and tools run before the first token, so time-to-first-token includes one classification call.
- **No KYC File Ingestion**: Missing KYC documents cannot be uploaded in chat; customers are given procedural checklists.

### Production Roadmap
- Connect tools to real Core-Banking Systems (Finacle/TCS BaNCS/Mambu) via mTLS REST APIs.
- Migrate JSON checkpointer to Redis Enterprise with automated TTL cleanup.
- Introduce bi-directional WebSocket support with client-side speech transcription.
- Implement automated human agent handoff via webhook queues when `action: "escalate"`.
