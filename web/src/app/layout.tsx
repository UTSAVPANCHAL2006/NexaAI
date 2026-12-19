import type { Metadata } from 'next';
import { Geist, Geist_Mono } from 'next/font/google';
import './globals.css';

const sans = Geist({ subsets: ['latin'], variable: '--font-sans', display: 'swap' });
const mono = Geist_Mono({ subsets: ['latin'], variable: '--font-mono', display: 'swap' });

export const metadata: Metadata = {
  title: 'NexaAI — a banking support agent that shows its work',
  description:
    'An agentic banking support assistant: live account, card, transaction and KYC tools plus hybrid RAG over bank policy. Built on LangGraph, OpenAI and Qdrant.',
  keywords: ['banking AI', 'customer support AI', 'LangGraph', 'agentic AI', 'RAG', 'Qdrant'],
  openGraph: {
    title: 'NexaAI — a banking support agent that shows its work',
    description: 'LangGraph banking agent: 20 core-banking tools, hybrid Qdrant + BM25 retrieval, streamed answers.',
    type: 'website',
  },
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className={`${sans.variable} ${mono.variable}`}>
      <body>{children}</body>
    </html>
  );
}
