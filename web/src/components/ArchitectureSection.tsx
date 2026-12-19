const steps = [
  {
    title: 'Guard',
    body: 'Masks card numbers, Aadhaar, PAN and OTPs, then blocks prompt injection and off-topic requests. Regex only.',
    tag: '0 LLM calls',
  },
  {
    title: 'Classify + extract',
    body: 'One structured call returns the intent, the tool to run (from a fixed list of 20) and every ID in the message.',
    tag: '1 fast LLM call',
  },
  {
    title: 'Resolve context',
    body: 'Account, card, case and transaction IDs are checkpointed per thread, so follow-ups like "block that card" resolve.',
    tag: 'Per-thread memory',
  },
  {
    title: 'Act or retrieve',
    body: '20 core-banking operations for live data and actions, or hybrid Qdrant + BM25 search over policy docs and past cases.',
    tag: 'Tools · RAG',
  },
  {
    title: 'Grounded answer',
    body: 'Prompted to answer only from tool results and retrieved documents, show cards as last 4 digits, and stream token by token.',
    tag: 'Streaming',
  },
];

export default function ArchitectureSection() {
  return (
    <section id="how" className="section">
      <div className="section-head">
        <span className="eyebrow">How it works</span>
        <h2 className="h2">The model picks a branch. The code owns the edges.</h2>
        <p className="lede" style={{ marginTop: 14 }}>
          Each message moves through a LangGraph state machine. Two steps call a model; the rest are plain, tested code.
        </p>
      </div>

      <ol className="steps" style={{ listStyle: 'none' }}>
        {steps.map((s, i) => (
          <li key={s.title} className="step">
            <span className="step-n mono">0{i + 1}</span>
            <h3 className="h3">{s.title}</h3>
            <p>{s.body}</p>
            <span className="chip step-tag">{s.tag}</span>
          </li>
        ))}
      </ol>
    </section>
  );
}
