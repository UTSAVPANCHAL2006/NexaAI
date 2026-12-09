'use client';

import { ArrowUpRight, CreditCard, FileCheck, HelpCircle, LifeBuoy, MessagesSquare, Receipt, Wallet, type LucideIcon } from 'lucide-react';
import { askAssistant } from '@/lib/ask';

type Tile = {
  icon: LucideIcon;
  title: string;
  body: string;
  prompt: string;
  span: 'span-2' | 'span-3' | 'span-4';
  dark?: boolean;
  extra?: React.ReactNode;
};

const tiles: Tile[] = [
  {
    icon: Wallet,
    title: 'Accounts & balances',
    body: 'Available and ledger balance, holds, recent transactions and a spending summary — with the linked card resolved automatically.',
    prompt: "What's the balance on ACC-1007, and which card is linked to it?",
    span: 'span-4',
    dark: true,
    extra: (
      <div className="mini-receipt mono" aria-label="Sample record from the mock database">
        <div><span>account</span><span>ACC-1007 · savings</span></div>
        <div><span>available</span><span>₹1,25,430.50</span></div>
        <div><span>on hold</span><span>₹3,020.25</span></div>
        <div><span>linked card</span><span>RuPay debit •••• 4521 · active</span></div>
      </div>
    ),
  },
  {
    icon: CreditCard,
    title: 'Card controls',
    body: 'Block, report lost or stolen, and request a replacement. If two cards share the same last 4 digits, it asks which one instead of guessing.',
    prompt: 'Block the card ending 4521 on ACC-1007, I lost it',
    span: 'span-2',
  },
  {
    icon: Receipt,
    title: 'Payment diagnostics',
    body: 'Failure reason and NPCI code for failed payments, pending UPI/NEFT tracking, and duplicate-charge detection.',
    prompt: 'Was I charged twice for TXN-9025?',
    span: 'span-2',
  },
  {
    icon: FileCheck,
    title: 'KYC & verification',
    body: 'KYC status and tier, PAN and Aadhaar verification, and exactly which documents are still missing.',
    prompt: 'Which KYC documents are missing for user_4?',
    span: 'span-2',
  },
  {
    icon: LifeBuoy,
    title: 'Disputes & cases',
    body: 'Track an existing case with its priority and SLA, or raise a new dispute linked to the account and transaction.',
    prompt: "What's the status of dispute CASE-3001?",
    span: 'span-2',
  },
  {
    icon: HelpCircle,
    title: 'Policy answers from documents',
    body: 'Hybrid retrieval — Qdrant dense vectors plus BM25 keywords — over 9 policy documents and past resolved cases. The answer is limited to what those documents say.',
    prompt: 'My UPI payment failed but the money was debited. When will I get it back?',
    span: 'span-3',
    dark: true,
  },
  {
    icon: MessagesSquare,
    title: 'Remembers the conversation',
    body: 'Mention an account once; follow-ups like "block that card" or "show its recent transactions" reuse it within the session.',
    prompt: 'Show recent transactions for ACC-1007',
    span: 'span-3',
  },
];

export default function CapabilitiesSection() {
  return (
    <section id="capabilities" className="section">
      <div className="section-head">
        <span className="eyebrow">Capabilities</span>
        <h2 className="h2">Every desk of a support centre, one assistant.</h2>
        <p className="lede" style={{ marginTop: 14 }}>
          Account data comes from tool calls and policy answers from retrieved documents, so the model is not asked to recall facts. Click any card to try it live.
        </p>
      </div>

      <div className="bento">
        {tiles.map((t) => {
          const Icon = t.icon;
          return (
            <article key={t.title} className={`tile ${t.span} ${t.dark ? 'card-dark' : 'card'}`}>
              <span className="tile-icon">
                <Icon size={17} strokeWidth={1.8} />
              </span>
              <div>
                <h3 className="h3" style={{ marginBottom: 6 }}>{t.title}</h3>
                <p>{t.body}</p>
              </div>
              {t.extra}
              <div className="tile-foot">
                <span className="sample" style={{ flex: 1, minWidth: 0, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                  “{t.prompt}”
                </span>
                <button className="ask-link" onClick={() => askAssistant(t.prompt)} aria-label={`Ask: ${t.prompt}`}>
                  Ask <ArrowUpRight size={14} />
                </button>
              </div>
            </article>
          );
        })}
      </div>
    </section>
  );
}
