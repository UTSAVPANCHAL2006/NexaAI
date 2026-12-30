'use client';

import { Fragment, useCallback, useEffect, useRef, useState, type ReactNode } from 'react';
import { ArrowUp, Check, Copy, RotateCcw, Square, Sparkles } from 'lucide-react';
import { ASK_EVENT } from '@/lib/ask';

/* ─── Types ─────────────────────────────────────────────────────────────── */
type Role = 'user' | 'assistant';
interface Message {
  id: string;
  role: Role;
  content: string;
  time?: string;
  streaming?: boolean;
  error?: boolean;
}
type Health = { status: string; retrieval?: string; qdrant?: string; llm?: string; generator?: string } | null;
type StepState = 'idle' | 'running' | 'done' | 'skipped';
type Trace = {
  guard: string;
  action: string;
  category: string;
  tool: string;
  toolOk: string;
  sources: string[];
  pii: string[];
};

const ACTION_LABEL: Record<string, string> = {
  call_tool: 'call a banking tool',
  retrieve: 'search policy docs',
  clarify: 'ask for a missing detail',
  escalate: 'escalate to a human',
  respond: 'reply directly',
  out_of_scope: 'not banking, decline politely',
  blocked: 'blocked',
};

/* Turn the backend's real routing decision into per-step detail lines. */
function describe(t: Trace): { states: StepState[]; details: string[] } {
  if (t.guard === 'blocked') {
    return {
      states: ['done', 'skipped', 'skipped', 'skipped'],
      details: ['Blocked: off-topic or injection attempt', 'Skipped — no model call', 'Skipped', 'Skipped — canned refusal'],
    };
  }
  const classify = `${t.category || 'general'} → ${ACTION_LABEL[t.action] ?? t.action}`;
  let act = 'Not needed for this message';
  let actState: StepState = 'skipped';
  if (t.tool) {
    act = `${t.tool.split(' > ').join('() → ')}()${t.toolOk === 'true' ? ' · ok' : t.toolOk === 'false' ? ' · needs input' : ''}`;
    actState = 'done';
  }
  if (t.sources.length) {
    act = (t.tool ? act + ' + ' : '') + t.sources.slice(0, 3).join(', ');
    actState = 'done';
  }
  const guard = t.pii?.length ? `Passed · masked ${t.pii.join(', ').replace(/_/g, ' ')}` : 'Passed';
  return { states: ['done', 'done', actState, 'running'], details: [guard, classify, act, 'Streaming answer…'] };
}

/* ─── Static content ────────────────────────────────────────────────────── */
const SUGGESTIONS = [
  { label: 'Balance · ACC-1007', prompt: "What's the balance on ACC-1007, and which card is linked to it?" },
  { label: 'Why did TXN-9025 fail?', prompt: 'Why did my Flipkart payment TXN-9025 fail?' },
  { label: 'Charged twice?', prompt: 'Was I charged twice for TXN-9025?' },
  { label: 'Block card 4521', prompt: 'Block the card ending 4521 on ACC-1007, I lost it' },
  { label: 'Missing KYC · user_4', prompt: 'Which KYC documents are missing for user_4?' },
  { label: 'UPI refund timeline', prompt: 'My UPI payment failed but the money was debited. When will I get it back?' },
];

const STEPS = [
  { name: 'Guard', desc: 'Rule-based injection & scope filter' },
  { name: 'Classify + extract', desc: 'Intent, urgency and IDs in one LLM call' },
  { name: 'Tools / retrieval', desc: 'Core-banking tools or Qdrant + BM25' },
  { name: 'Generate', desc: 'Grounded answer, streamed token by token' },
];

const WELCOME: Message = {
  id: 'welcome',
  role: 'assistant',
  content:
    "Hi, I'm the NexaBank assistant. I can check **balances**, **block or replace cards**, explain **failed, pending or duplicate payments**, look up **KYC** and open or track **disputes** — and answer questions from the bank's policy documents.\n\nThis demo runs on mock customers, so try one of the prompts below.",
};

const newId = (p: string) => `${p}-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
const clock = () => new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });

/* ─── Tiny, safe markdown (bold, code, lists, headings, tables) ─────────── */
function inline(text: string): ReactNode[] {
  return text.split(/(\*\*[^*]+\*\*|`[^`]+`)/g).map((part, i) => {
    if (part.startsWith('**') && part.endsWith('**')) return <strong key={i}>{part.slice(2, -2)}</strong>;
    if (part.startsWith('`') && part.endsWith('`')) return <code key={i}>{part.slice(1, -1)}</code>;
    return <Fragment key={i}>{part}</Fragment>;
  });
}

function Markdown({ text }: { text: string }) {
  const blocks: ReactNode[] = [];
  let list: { ordered: boolean; items: string[] } | null = null;
  let para: string[] = [];
  let table: string[][] = [];
  let lastTableLineClosed = true;

  // "| a | b |" -> ["a", "b"]
  const cells = (line: string) => line.trim().replace(/^\|/, '').replace(/\|$/, '').split('|').map((c) => c.trim());
  // "|---|:---:|" is the header separator row
  const isSeparator = (line: string) => /^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$/.test(line);

  const flushPara = () => {
    if (para.length) {
      blocks.push(
        <p key={blocks.length}>
          {para.map((l, i) => (
            <Fragment key={i}>
              {i > 0 && <br />}
              {inline(l)}
            </Fragment>
          ))}
        </p>
      );
      para = [];
    }
  };
  const flushList = () => {
    if (list) {
      const items = list.items.map((it, i) => <li key={i}>{inline(it)}</li>);
      blocks.push(list.ordered ? <ol key={blocks.length}>{items}</ol> : <ul key={blocks.length}>{items}</ul>);
      list = null;
    }
  };

  const flushTable = () => {
    if (table.length) {
      const [head, ...rows] = table;
      blocks.push(
        <div key={blocks.length} className="md-table">
          <table>
            <thead>
              <tr>{head.map((c, i) => <th key={i}>{inline(c)}</th>)}</tr>
            </thead>
            <tbody>
              {rows.map((r, i) => (
                <tr key={i}>{head.map((_, j) => <td key={j}>{inline(r[j] ?? '')}</td>)}</tr>
              ))}
            </tbody>
          </table>
        </div>
      );
      table = [];
    }
  };

  for (const raw of text.split('\n')) {
    const line = raw.trimEnd();
    if (table.length && line.trim() === '|') continue; // row's closing "|" wrapped onto its own line
    if (line.trim().startsWith('|')) {
      flushPara();
      flushList();
      if (!isSeparator(line)) table.push(cells(line));
      lastTableLineClosed = line.trim().endsWith('|');
      continue;
    }
    if (table.length && line.trim() && !lastTableLineClosed) {
      // a long cell wrapped onto the next line: join it to the last cell
      const row = table[table.length - 1];
      const extra = cells(line);
      row[row.length - 1] = `${row[row.length - 1]} ${extra[0]}`.trim();
      row.push(...extra.slice(1));
      lastTableLineClosed = line.trim().endsWith('|');
      continue;
    }
    flushTable();
    const bullet = line.match(/^\s*[-*•]\s+(.*)$/);
    const ordered = line.match(/^\s*\d+[.)]\s+(.*)$/);
    const heading = line.match(/^#{1,6}\s+(.*)$/);
    if (bullet || ordered) {
      flushPara();
      const isOrdered = Boolean(ordered);
      if (!list || list.ordered !== isOrdered) {
        flushList();
        list = { ordered: isOrdered, items: [] };
      }
      list.items.push((bullet ?? ordered)![1]);
    } else if (heading) {
      flushPara();
      flushList();
      blocks.push(<h4 key={blocks.length}>{inline(heading[1])}</h4>);
    } else if (!line.trim()) {
      flushPara();
      flushList();
    } else {
      flushList();
      para.push(line);
    }
  }
  flushPara();
  flushList();
  flushTable();
  return <div className="md">{blocks}</div>;
}

/* ─── Component ─────────────────────────────────────────────────────────── */
export default function LiveChatCopilot() {
  const [messages, setMessages] = useState<Message[]>([WELCOME]);
  const [input, setInput] = useState('');
  const [loading, setLoading] = useState(false);
  const [threadId, setThreadId] = useState('');
  const [copiedId, setCopiedId] = useState<string | null>(null);
  const [health, setHealth] = useState<Health>(null);
  const [steps, setSteps] = useState<StepState[]>(['idle', 'idle', 'idle', 'idle']);
  const [details, setDetails] = useState<string[] | null>(null);
  const [timing, setTiming] = useState<{ first?: number; total?: number; plan?: number }>({});

  const scrollRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const abortRef = useRef<AbortController | null>(null);

  /* session + backend status */
  useEffect(() => {
    let saved = localStorage.getItem('nexabank_thread_id');
    if (!saved) {
      saved = newId('session');
      localStorage.setItem('nexabank_thread_id', saved);
    }
    // localStorage only exists after mount; reading it in render would break hydration.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    setThreadId(saved);

    fetch('/api/health')
      .then((r) => r.json())
      .then(setHealth)
      .catch(() => setHealth({ status: 'down' }));
  }, []);

  const scrollToBottom = () => {
    const el = scrollRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  };

  const send = useCallback(
    async (text?: string) => {
      const q = (text ?? input).trim();
      if (!q || loading) return;

      setInput('');
      const aiId = newId('a');
      setMessages((prev) => [
        ...prev,
        { id: newId('u'), role: 'user', content: q, time: clock() },
        { id: aiId, role: 'assistant', content: '', streaming: true, time: clock() },
      ]);
      setLoading(true);
      setTiming({});
      requestAnimationFrame(scrollToBottom);

      // Steps 1-3 run on the server before any token; the real outcome arrives
      // with the response headers, so until then they are simply "in progress".
      setSteps(['running', 'running', 'running', 'idle']);
      setDetails(null);

      const started = performance.now();
      const controller = new AbortController();
      abortRef.current = controller;
      const update = (patch: Partial<Message>) =>
        setMessages((prev) => prev.map((m) => (m.id === aiId ? { ...m, ...patch } : m)));

      try {
        const res = await fetch('/api/chat', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ ticket: q, thread_id: threadId || undefined }),
          signal: controller.signal,
        });

        if (res.status === 429) {
          let wait = 60;
          try {
            wait = (await res.json()).retry_after_seconds ?? wait;
          } catch {}
          throw new Error(`You're sending messages quickly — please try again in ${wait}s.`);
        }
        if (res.status === 422) {
          throw new Error('That message is too long. Please keep it under 2000 characters.');
        }
        if (!res.ok || !res.body) {
          const detail = await res.text().catch(() => '');
          throw new Error(
            res.status === 502
              ? 'Cannot reach the assistant backend. Start it with `uvicorn app.api:app --port 8000`.'
              : detail || `Request failed (${res.status}).`
          );
        }

        const h = res.headers;
        if (h.get('x-agent-guard')) {
          const d = describe({
            guard: h.get('x-agent-guard') ?? '',
            action: h.get('x-agent-action') ?? '',
            category: h.get('x-agent-category') ?? '',
            tool: h.get('x-agent-tool') ?? '',
            toolOk: h.get('x-agent-tool-ok') ?? '',
            sources: (h.get('x-agent-sources') ?? '').split(',').filter(Boolean),
            pii: (h.get('x-agent-pii') ?? '').split(',').filter(Boolean),
          });
          setSteps(d.states);
          setDetails(d.details);
        } else {
          setSteps(['done', 'done', 'done', 'running']);
        }

        const reader = res.body.getReader();
        const decoder = new TextDecoder();
        let full = '';
        let first = true;
        while (true) {
          const { value, done } = await reader.read();
          if (done) break;
          const chunk = decoder.decode(value, { stream: true });
          if (!chunk) continue;
          if (first) {
            first = false;
            const plan = Number(res.headers.get('x-agent-plan-ms'));
            setTiming({ first: Math.round(performance.now() - started), plan: Number.isFinite(plan) && plan > 0 ? plan : undefined });
          }
          full += chunk;
          const snapshot = full;
          update({ content: snapshot });
          const el = scrollRef.current;
          if (el && el.scrollHeight - el.scrollTop - el.clientHeight < 120) el.scrollTop = el.scrollHeight;
        }
        update({ streaming: false, content: full || '_(empty response)_' });
        setSteps((prev) => prev.map((st, i) => (i === 3 && st === 'running' ? 'done' : st)));
        setDetails((prev) => (prev ? prev.map((d, i) => (i === 3 && d === 'Streaming answer…' ? 'Answer delivered' : d)) : prev));
        setTiming((t) => ({ ...t, total: Math.round(performance.now() - started) }));
      } catch (err) {
        setSteps(['idle', 'idle', 'idle', 'idle']);
        setDetails(null);
        if (err instanceof DOMException && err.name === 'AbortError') {
          setMessages((prev) =>
            prev.map((m) =>
              m.id === aiId ? { ...m, streaming: false, content: (m.content || '') + '\n\n_Stopped._' } : m
            )
          );
        } else {
          update({ streaming: false, error: true, content: err instanceof Error ? err.message : String(err) });
        }
      } finally {
        abortRef.current = null;
        setLoading(false);
        inputRef.current?.focus();
      }
    },
    [input, loading, threadId]
  );

  /* "Ask in chat" buttons elsewhere on the page */
  const sendRef = useRef(send);
  useEffect(() => {
    sendRef.current = send;
  }, [send]);
  useEffect(() => {
    const onAsk = (e: Event) => sendRef.current((e as CustomEvent<string>).detail);
    window.addEventListener(ASK_EVENT, onAsk);
    return () => window.removeEventListener(ASK_EVENT, onAsk);
  }, []);

  /* keep the newest message in view when one is added or fails */
  const lastMsg = messages[messages.length - 1];
  useEffect(() => {
    requestAnimationFrame(scrollToBottom);
  }, [messages.length, lastMsg?.error]);

  /* auto-grow composer */
  useEffect(() => {
    const el = inputRef.current;
    if (!el) return;
    el.style.height = '0px';
    el.style.height = `${Math.min(el.scrollHeight, 140)}px`;
  }, [input]);

  const reset = () => {
    abortRef.current?.abort();
    const id = newId('session');
    localStorage.setItem('nexabank_thread_id', id);
    setThreadId(id);
    setMessages([WELCOME]);
    setSteps(['idle', 'idle', 'idle', 'idle']);
    setDetails(null);
    setTiming({});
  };

  const copy = (m: Message) => {
    navigator.clipboard.writeText(m.content);
    setCopiedId(m.id);
    setTimeout(() => setCopiedId(null), 1600);
  };

  const status = (() => {
    if (!health) return { cls: '', label: 'Checking backend…' };
    if (health.status !== 'ok') return { cls: 'bad', label: 'Backend offline' };
    if (health.retrieval === 'hybrid') return { cls: 'ok', label: 'Online · Hybrid RAG' };
    return { cls: 'warn', label: 'Online · BM25 fallback' };
  })();

  const showSuggestions = messages.length <= 1 && !loading;

  return (
    <div className="workspace">
      {/* ── Chat ── */}
      <div className="chat">
        <div className="chat-head">
          <div className="chat-title">
            <span className="brand-orb" style={{ width: 22, height: 22 }} aria-hidden />
            <strong>NexaBank Assistant</strong>
            <span className="mono hide-xs">{threadId}</span>
          </div>
          <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
            <span className="chip" title={health?.qdrant ? `Qdrant: ${health.qdrant}` : undefined}>
              <span className={`chip-dot ${status.cls}`} />
              {status.label}
            </span>
            <button className="pill pill-sm pill-white" onClick={reset} aria-label="Start a new conversation">
              <RotateCcw size={13} /> New
            </button>
          </div>
        </div>

        <div className="chat-scroll" ref={scrollRef} aria-live="polite">
          {messages.map((m) =>
            m.role === 'user' ? (
              <div key={m.id} className="msg user">
                <div className="msg-body">
                  <div className="bubble">{m.content}</div>
                  <div className="msg-meta">{m.time}</div>
                </div>
              </div>
            ) : (
              <div key={m.id} className={`msg bot${m.error ? ' error' : ''}`}>
                <span className="msg-avatar brand-orb" aria-hidden />
                <div className="msg-body">
                  <div className="bubble">
                    {m.streaming && !m.content ? (
                      <span className="typing" aria-label="Assistant is thinking">
                        <span />
                        <span />
                        <span />
                      </span>
                    ) : (
                      <>
                        <Markdown text={m.content} />
                        {m.streaming && <span className="caret" aria-hidden />}
                      </>
                    )}
                  </div>
                  {!m.streaming && m.id !== 'welcome' && (
                    <div className="msg-meta">
                      {m.time}
                      <button onClick={() => copy(m)} aria-label="Copy answer">
                        {copiedId === m.id ? <Check size={12} /> : <Copy size={12} />}
                        {copiedId === m.id ? 'Copied' : 'Copy'}
                      </button>
                    </div>
                  )}
                </div>
              </div>
            )
          )}
        </div>

        {showSuggestions && (
          <div className="chat-suggest">
            {SUGGESTIONS.map((s) => (
              <button key={s.label} className="pill pill-sm pill-white" onClick={() => send(s.prompt)}>
                {s.label}
              </button>
            ))}
          </div>
        )}

        <form
          className="composer"
          onSubmit={(e) => {
            e.preventDefault();
            send();
          }}
        >
          <textarea
            maxLength={2000}
            ref={inputRef}
            rows={1}
            value={input}
            placeholder="Ask about a balance, a card, a payment, KYC or a policy…"
            aria-label="Message"
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
                e.preventDefault();
                send();
              }
            }}
          />
          {loading ? (
            <button
              type="button"
              className="icon-btn pill-white"
              onClick={() => abortRef.current?.abort()}
              aria-label="Stop generating"
            >
              <Square size={12} fill="currentColor" />
            </button>
          ) : (
            <button type="submit" className="icon-btn pill-blue" disabled={!input.trim()} aria-label="Send">
              <ArrowUp size={17} />
            </button>
          )}
        </form>
        <div className="chat-foot">Demo data only · never share a real card number, PIN or OTP</div>
      </div>

      {/* ── Pipeline tile ── */}
      <aside className="pipeline" aria-label="Agent pipeline">
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
          <span className="pipe-label">Agent pipeline</span>
          <Sparkles size={14} color="#8b8b93" />
        </div>
        <ol className="pipe-steps">
          {STEPS.map((s, i) => (
            <li key={s.name} className={`pipe-step ${steps[i]}`}>
              <span className="pipe-dot">
                {steps[i] === 'done' ? <Check size={12} strokeWidth={3} /> : steps[i] === 'skipped' ? <span>–</span> : <span>{i + 1}</span>}
              </span>
              <div>
                <div className="pipe-name">{s.name}</div>
                <div className={`pipe-desc${details ? ' real' : ''}`}>{details?.[i] ?? s.desc}</div>
              </div>
            </li>
          ))}
        </ol>
        <div className="pipe-foot">
          <div>
            <div className="stat-k">First token</div>
            <div className="stat-v mono" title="Browser: send → first answer token. Includes network, guard, classifier, tool/retrieval and the answer model's first token.">
              {timing.first != null ? `${timing.first} ms` : '—'}
            </div>
            {timing.plan != null && <div className="stat-k" style={{ marginTop: 2 }}>agent plan {timing.plan} ms</div>}
          </div>
          <div>
            <div className="stat-k">Total</div>
            <div className="stat-v mono">{timing.total != null ? `${(timing.total / 1000).toFixed(1)} s` : '—'}</div>
          </div>
          <div>
            <div className="stat-k">Retrieval</div>
            <div className="stat-v">{health?.retrieval === 'hybrid' ? 'Qdrant + BM25' : health?.retrieval === 'bm25' ? 'BM25 only' : '—'}</div>
          </div>
          <div>
            <div className="stat-k">Models</div>
            <div className="stat-v mono" style={{ fontSize: 11, lineHeight: 1.35, overflow: 'hidden', textOverflow: 'ellipsis' }}
                 title="Router: intent + entities. Answer: writes the reply.">
              {health?.llm ? <>router {health.llm.split('/').pop()}<br />answer {(health.generator ?? health.llm).split('/').pop()}</> : '—'}
            </div>
          </div>
        </div>
      </aside>
    </div>
  );
}
