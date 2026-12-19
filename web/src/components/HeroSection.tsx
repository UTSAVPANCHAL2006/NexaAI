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
          <span className="soft">that shows</span> its work.
        </h1>
        <p className="lede">
          Ask about a balance, a card or a failed payment. Answers come from a banking tool or a policy
          document, and the panel beside the chat shows which one, before the first word streams in.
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
