'use client';

import { ArrowUpRight } from 'lucide-react';
import { askAssistant } from '@/lib/ask';

const profiles = [
  { id: 'ACC-1007', name: 'Karan Khan · savings', detail: '₹1,25,430.50 available · RuPay debit ending 4521', tag: 'Balance', prompt: "What's the balance on ACC-1007, and which card is linked to it?" },
  { id: 'TXN-9025', name: 'Failed Flipkart UPI payment', detail: '₹2,499 · NPCI timeout (U30) · retried a minute later', tag: 'Failed payment', prompt: 'Why did my Flipkart payment TXN-9025 fail?' },
  { id: 'CASE-3001', name: 'Unauthorised UPI debit dispute', detail: 'Open · high priority · linked to TXN-9025', tag: 'Dispute', prompt: "What's the status of dispute CASE-3001?" },
  { id: 'user_4', name: 'Isha Iyer · partial KYC', detail: 'Pending · current address proof missing', tag: 'KYC', prompt: 'Which KYC documents are missing for user_4?' },
  { id: 'TXN-9003', name: 'Pending UPI credit', detail: '₹733.50 · expected to settle by 16 Sep', tag: 'Pending', prompt: 'Is TXN-9003 still pending?' },
];

export default function DemoSection() {
  return (
    <section id="profiles" className="section">
      <div className="section-head">
        <span className="eyebrow">Test data</span>
        <h2 className="h2">Pre-loaded customers to try.</h2>
        <p className="lede" style={{ marginTop: 14 }}>
          The demo runs on a mock core-banking database of 30 customers. These records cover the main paths through the agent.
        </p>
      </div>

      <div className="rows">
        {profiles.map((p) => (
          <div key={p.id} className="row">
            <span className="mono">{p.id}</span>
            <div>
              <div className="row-name">{p.name}</div>
              <div className="row-detail">{p.detail}</div>
            </div>
            <span className="hide-sm">
              <span className="chip">{p.tag}</span>
            </span>
            <button className="pill pill-sm pill-white" onClick={() => askAssistant(p.prompt)}>
              Ask <ArrowUpRight size={13} />
            </button>
          </div>
        ))}
      </div>
    </section>
  );
}
