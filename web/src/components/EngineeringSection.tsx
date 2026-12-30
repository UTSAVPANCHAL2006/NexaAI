const metrics = [
  { v: '0.88', k: 'Answer relevancy', note: 'DeepEval, LLM judge' },
  { v: '0.89', k: 'Hallucination', note: 'DeepEval, LLM judge' },
  { v: '1.00', k: 'Contextual precision', note: 'retrieval cases' },
  { v: '0.03 ms', k: 'Guard per message', note: 'regex, no model' },
  { v: '108', k: 'Tests', note: 'run without API keys' },
];

const failures = [
  ['Classifier returns invalid JSON', 'Keyword router picks the tool; IDs still come from regex'],
  ['Answer model is down', 'Reply is built from the tool result or the top document'],
  ['Model writes a tool request, not a reply', 'Caught in the first 40 characters and replaced'],
  ['Qdrant is unreachable', 'Retrieval drops to BM25; /health says so'],
  ['Redis is unreachable', 'Rate limiter lets requests through'],
  ['Two cards end in 4521', 'Asks which account instead of guessing'],
  ["Card belongs to another account", 'Refuses to block it and asks to confirm'],
  ['Any crash inside the agent', 'Customer sees a short apology; the trace goes to the log'],
];

export default function EngineeringSection() {
  return (
    <section id="engineering" className="section">
      <div className="section-head">
        <span className="eyebrow">Engineering</span>
        <h2 className="h2">Any dependency can fail. The chat still answers.</h2>
        <p className="lede" style={{ marginTop: 14 }}>
          Each fallback below has a test that breaks the dependency on purpose. Scores come from{' '}
          <span className="mono">tests/evaluate_quality.py</span> on a 15-case set.
        </p>
      </div>

      <div className="metrics">
        {metrics.map((m) => (
          <div key={m.k} className="metric">
            <div className="metric-v">{m.v}</div>
            <div className="metric-k">{m.k}</div>
            <div className="metric-note">{m.note}</div>
          </div>
        ))}
      </div>

      <div className="eng-grid">
        <div>
          <h3 className="h3">When something breaks</h3>
          <div className="kv" style={{ marginTop: 16 }}>
            {failures.map(([what, result]) => (
              <div key={what} className="fail-row">
                <span className="k">{what}</span>
                <span>{result}</span>
              </div>
            ))}
          </div>
        </div>

        <div>
          <h3 className="h3">PII never reaches the model</h3>
          <p className="eng-p">
            Masked with regex at the graph&apos;s entry, before any prompt, log line, memory write or trace. The last
            four card digits stay, because the card tools need them.
          </p>
          <div className="card-dark code-tile" style={{ marginTop: 16 }}>
            <div className="code-body" style={{ whiteSpace: 'pre-wrap' }}>
              <span className="c-k">customer</span>
              {'\n'}My card 4111 1111 1111 1234 is lost, otp is 482913
              {'\n\n'}
              <span className="c-k">model, memory, logs</span>
              {'\n'}My card <span className="c-s">XXXX-XXXX-XXXX-1234</span> is lost, otp{' '}
              <span className="c-s">[REDACTED]</span>
              {'\n\n'}
              <span className="c-k">X-Agent-Pii</span>
              {'\n'}otp,card
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}
