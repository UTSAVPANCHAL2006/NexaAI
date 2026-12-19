import time

from fastapi import FastAPI
from fastapi.responses import PlainTextResponse, StreamingResponse
from pydantic import BaseModel, Field

from app.config.config import (
    OPENAI_API_KEY,
    OPENAI_MODEL_NAME,
    GROQ_API_KEY,
    GROQ_MODEL_NAME,
    GROQ_GEN_MODEL,
    GROQ_BASE_URL,
    KB_DIR,
    RESOLVED_TICKETS_FILE,
    CHUNK_SIZE,
    CHUNK_OVERLAP,
    EMBEDDING_MODEL,
    LANGFUSE_ENABLED,
    QDRANT_URL,
    QDRANT_API_KEY,
    QDRANT_COLLECTION,
    VECTOR_SIZE,
)
from langchain_openai import ChatOpenAI

from app.rag.llm import LLM
from app.rag.loader import Loader
from app.rag.chunk import Chunker
from app.rag.embedding import Embedding
from app.rag.qdrant import QdrantDB
from app.rag.retriever import Retriever
from app.rag.generate import Generator

from app.agents.graph import AgentGraph
from app.agents.tools.account_tool import AccountTool
from app.agents.tools.card_tool import CardTool
from app.agents.tools.persist import demo_session
from app.agents.tools.transaction_tool import TransactionTool
from app.agents.tools.kyc_tool import KycTool
from app.agents.tools.ticket_tool import TicketTool
from app.agents.tools.user_tool import UserTool

from app.middleware.rate_limiter import RateLimitMiddleware
from app.common.logger import get_logger

logger = get_logger(__name__)

# Shown to the customer when something breaks inside the agent. The real error
# (with file paths and stack trace) goes to the server log only.
SAFE_ERROR = "Sorry, something went wrong on our side. Please try again in a moment."

if not OPENAI_API_KEY:
    raise RuntimeError(
        "OPENAI_API_KEY is not set. Copy .env.example to .env and add your key "
        "(it is needed for embeddings and, without GROQ_API_KEY, for the LLM)."
    )

print("Loading LLM...")
llm = LLM(model=OPENAI_MODEL_NAME, api_key=OPENAI_API_KEY).get_llm()

print("Loading documents...")
loader = Loader(kb_path=KB_DIR, resolved_path=RESOLVED_TICKETS_FILE)
docs = loader.load_all_documents()

chunker = Chunker(chunk_size=CHUNK_SIZE, chunk_overlap=CHUNK_OVERLAP)
chunks = chunker.create_text_chunks(docs)

print("Loading embedding model...")
embedding = Embedding(model_name=EMBEDDING_MODEL)
embedding_model = embedding.get_embedding()

vectorstore = None
qdrant_status = "disabled"
try:
    qdrant = QdrantDB(
        qdrant_url=QDRANT_URL,
        collection_name=QDRANT_COLLECTION,
        vector_size=VECTOR_SIZE,
        api_key=QDRANT_API_KEY,
    )
    vectorstore = qdrant.sync(documents=chunks, embedding_model=embedding_model)
    qdrant_status = "ok"
except Exception as qdrant_err:
    # Don't take the whole API down: keyword (BM25) retrieval still answers
    # policy questions, and every tool path works without Qdrant.
    qdrant_status = f"error: {type(qdrant_err).__name__}"
    print(
        f"[qdrant] WARNING: could not use Qdrant at {QDRANT_URL} "
        f"(collection={QDRANT_COLLECTION}): {qdrant_err}\n"
        "[qdrant] Falling back to BM25-only retrieval. Check QDRANT_URL / QDRANT_API_KEY in .env."
    )

retriever = Retriever(documents=chunks, vectorstore=vectorstore)
print(f"Retriever mode: {retriever.mode}")

if GROQ_API_KEY:
    print(f"Loading Groq classifier ({GROQ_MODEL_NAME}) for routing & entity extraction...")
    fast_llm = ChatOpenAI(
        model=GROQ_MODEL_NAME,
        api_key=GROQ_API_KEY,
        base_url=GROQ_BASE_URL,
        temperature=0,
        max_tokens=800,  # reasoning models need room before the JSON
    )
    print(f"Loading Groq generator ({GROQ_GEN_MODEL}) for fast LPU streaming...")
    gen_llm = ChatOpenAI(
        model=GROQ_GEN_MODEL,
        api_key=GROQ_API_KEY,
        base_url=GROQ_BASE_URL,
        temperature=0,
    )
else:
    fast_llm = llm
    gen_llm = llm

# fast_llm → qwen/qwen3.8-27b  (Groq LPU) — classify + entity, ~200ms, Groq qwen bucket
# gen_llm  → gpt-oss-120b      (Groq LPU) — streaming generation, ~150ms TTFT, separate bucket
generator = Generator(gen_llm)
account_tool = AccountTool()
card_tool = CardTool()
transaction_tool = TransactionTool()
kyc_tool = KycTool()
ticket_tool = TicketTool()
user_tool = UserTool()

print("Compiling graph...")
graph = AgentGraph(
    retriever=retriever,
    generator=generator,
    classify=fast_llm,   # Groq — fast unified classify+entity
    llm=fast_llm,        # Groq — passed through (not used for generation)
    account_tool=account_tool,
    card_tool=card_tool,
    transaction_tool=transaction_tool,
    kyc_tool=kyc_tool,
    ticket_tool=ticket_tool,
    user_tool=user_tool,
)

from fastapi.middleware.cors import CORSMiddleware

TRACE_HEADERS = [
    "X-Agent-Guard", "X-Agent-Action", "X-Agent-Category",
    "X-Agent-Tool", "X-Agent-Tool-Ok", "X-Agent-Sources", "X-Agent-Pii", "X-Agent-Plan-Ms",
]

app = FastAPI(title="NexaBank AI", version="1.1.0")
# Starlette runs the LAST added middleware first. CORS must wrap the rate
# limiter so 429 responses still carry CORS headers (otherwise the browser
# reports a CORS error instead of "too many requests").
app.add_middleware(RateLimitMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=TRACE_HEADERS,
)


class ChatRequest(BaseModel):
    # A support message is short. The limit stops a huge paste from burning tokens.
    ticket: str = Field(min_length=1, max_length=2000)
    thread_id: str = Field(min_length=1, max_length=100)


@app.get("/health")
async def health():
    return {
        "status": "ok",
        "service": "banking-assistant-api",
        "retrieval": retriever.mode,
        "qdrant": qdrant_status,
        "llm": GROQ_MODEL_NAME if GROQ_API_KEY else OPENAI_MODEL_NAME,          # router (classifier)
        "generator": GROQ_GEN_MODEL if GROQ_API_KEY else OPENAI_MODEL_NAME,     # writes the answer
    }


@app.post("/chat")
def chat_endpoint(request: ChatRequest):
    callbacks = []
    if LANGFUSE_ENABLED:
        from langfuse.langchain import CallbackHandler
        callbacks.append(CallbackHandler())

    # Guard → Classify → Tool/Retriever run first (sync, in FastAPI's threadpool),
    # so their real decision can go out as headers before the first token.
    try:
        # Tool writes (block card, open a case) stay inside this conversation.
        plan_started = time.perf_counter()
        with demo_session(request.thread_id):
            config, partial = graph.prepare(
                ticket=request.ticket, thread_id=request.thread_id, callbacks=callbacks
            )
    except Exception as e:
        logger.exception(f"Agent error for thread {request.thread_id}: {e}")
        return PlainTextResponse(SAFE_ERROR, status_code=500)

    plan_ms = round((time.perf_counter() - plan_started) * 1000)
    t = graph.trace(partial)
    headers = {
        "X-Agent-Guard": t["guard"],
        "X-Agent-Action": t["action"],
        "X-Agent-Category": t["category"],
        "X-Agent-Tool": t["tool"],
        "X-Agent-Tool-Ok": t["tool_ok"],
        "X-Agent-Sources": ",".join(t["sources"]),
        "X-Agent-Pii": t["pii"],
        # Guard + classifier + tool/retrieval time on the server, before the answer streams.
        "X-Agent-Plan-Ms": str(plan_ms),
        "Cache-Control": "no-cache",
    }

    def token_stream():
        try:
            yield from graph.stream_answer(config, partial)
        except Exception as e:
            logger.exception(f"Streaming error for thread {request.thread_id}: {e}")
            yield f"\n\n{SAFE_ERROR}"

    return StreamingResponse(token_stream(), media_type="text/plain; charset=utf-8", headers=headers)
