# NexaAI web

Next.js 16 site and chat client for the NexaAI agent.

```bash
npm install
BACKEND_API_URL=http://localhost:8000 npm run dev
```

`src/app/api/chat/route.ts` proxies `POST /api/chat` to the FastAPI `/chat` endpoint and
streams the reply through unchanged, forwarding the agent's `X-Agent-*` headers.
`src/app/api/health/route.ts` proxies `/health`. The browser never calls the API directly, so
its URL stays server-side.
