import { ArrowDown } from 'lucide-react';
import LiveChatCopilot from './LiveChatCopilot';

export default function HeroSection() {
  return (
    <section id="top" className="section hero">
      <div className="grid-bg" aria-hidden />

      <div className="hero-copy">
        <span className="chip">
          <span className="chip-dot ok" /> LangGraph agent · Hybrid RAG · 20 banking tools
        </span>
        <h1 className="h1">
          Banking support
          <br />
          <span className="soft">that actually</span> resolves.
        </h1>
        <p className="lede">
          An agentic support assistant for retail banking. It reads live account data through tools, answers
          policy questions from retrieved documents, and remembers the conversation — streamed in real time.
        </p>
        <div className="hero-ctas">
          <a href="#assistant" className="pill pill-lg pill-blue">
            Start a conversation
          </a>
          <a href="#how" className="pill pill-lg pill-white">
            See how it works <ArrowDown size={15} />
          </a>
        </div>
      </div>

      <div id="assistant" style={{ scrollMarginTop: 90 }}>
        <LiveChatCopilot />
      </div>
    </section>
  );
}
