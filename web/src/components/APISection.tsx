'use client';

import { useState } from 'react';
import { Check, Copy } from 'lucide-react';

const examples = {
  curl: `curl -N -X POST http://127.0.0.1:8000/chat \\
  -H "Content-Type: application/json" \\
  -H "X-Thread-ID: demo-1" \\
  -d '{"ticket": "Balance for ACC-1007?", "thread_id": "demo-1"}'`,
  python: `import httpx

with httpx.stream(
    "POST", "http://127.0.0.1:8000/chat",
    json={"ticket": "Balance for ACC-1007?", "thread_id": "demo-1"},
    headers={"X-Thread-ID": "demo-1"},
    timeout=60,
) as r:
    for chunk in r.iter_text():
        print(chunk, end="", flush=True)`,
  typescript: `const res = await fetch("http://127.0.0.1:8000/chat", {
  method: "POST",
  headers: { "Content-Type": "application/json", "X-Thread-ID": "demo-1" },
  body: JSON.stringify({ ticket: "Balance for ACC-1007?", thread_id: "demo-1" }),
});

const reader = res.body!.getReader();
const decoder = new TextDecoder();
for (;;) {
  const { value, done } = await reader.read();
  if (done) break;
  process.stdout.write(decoder.decode(value));
}`,
};
type Lang = keyof typeof examples;

/* Light-touch highlighting: strings and a few keywords. */
function highlight(code: string) {
  return code.split(/("[^"\n]*"|'[^'\n]*')/g).map((part, i) =>
    /^["']/.test(part) ? (
      <span key={i} className="c-s">{part}</span>
    ) : (
      part.split(/\b(import|with|as|for|const|await|if|break|in)\b/g).map((p, j) =>
        j % 2 ? <span key={`${i}-${j}`} className="c-k">{p}</span> : p
      )
    )
  );
}

const facts = [
  ['Endpoint', 'POST /chat'],
  ['Body', '{ ticket, thread_id }'],
  ['Response', 'text/plain, streamed'],
  ['Memory', 'per thread_id'],
  ['Rate limit', '5 req / 60 s per thread'],
  ['Health', 'GET /health'],
];

export default function APISection() {
  const [lang, setLang] = useState<Lang>('curl');
  const [copied, setCopied] = useState(false);

  const copy = () => {
    navigator.clipboard.writeText(examples[lang]);
    setCopied(true);
    setTimeout(() => setCopied(false), 1600);
  };

  return (
    <section id="api" className="section">
      <div className="api">
        <div>
          <span className="eyebrow">API</span>
          <h2 className="h2">One streaming endpoint.</h2>
          <p className="lede" style={{ marginTop: 14 }}>
            Send a message and a thread id; read tokens as they are generated. Reuse the thread id and the agent
            keeps the account, card and case context.
          </p>
          <div className="kv">
            {facts.map(([k, v]) => (
              <div key={k}>
                <span className="k">{k}</span>
                <span className="mono" style={{ fontSize: 13 }}>{v}</span>
              </div>
            ))}
          </div>
        </div>

        <div className="card-dark code-tile">
          <div className="code-head">
            <div className="code-tabs" role="tablist">
              {(Object.keys(examples) as Lang[]).map((l) => (
                <button key={l} role="tab" aria-selected={lang === l} className={lang === l ? 'active' : ''} onClick={() => setLang(l)}>
                  {l === 'typescript' ? 'TypeScript' : l === 'python' ? 'Python' : 'cURL'}
                </button>
              ))}
            </div>
            <button className="pill pill-sm" style={{ color: '#a1a1aa' }} onClick={copy} aria-label="Copy code">
              {copied ? <Check size={13} /> : <Copy size={13} />} {copied ? 'Copied' : 'Copy'}
            </button>
          </div>
          <pre className="code-body">{highlight(examples[lang])}</pre>
        </div>
      </div>
    </section>
  );
}
