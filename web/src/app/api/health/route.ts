import { NextResponse } from 'next/server';

export const runtime = 'nodejs';
export const dynamic = 'force-dynamic';

// Proxies the FastAPI /health so the UI can show whether retrieval is
// hybrid (Qdrant + BM25) or running on the BM25 fallback.
export async function GET() {
  const backendUrl = process.env.BACKEND_API_URL || 'http://127.0.0.1:8000';
  try {
    const res = await fetch(`${backendUrl}/health`, { cache: 'no-store', signal: AbortSignal.timeout(4000) });
    if (!res.ok) return NextResponse.json({ status: 'down' }, { status: 200 });
    return NextResponse.json(await res.json());
  } catch {
    return NextResponse.json({ status: 'down' }, { status: 200 });
  }
}
