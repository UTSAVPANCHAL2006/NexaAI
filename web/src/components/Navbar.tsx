'use client';

import { useEffect, useState } from 'react';
import { Menu, X, ArrowUpRight } from 'lucide-react';

const links = [
  { href: '#assistant', label: 'Assistant' },
  { href: '#capabilities', label: 'Capabilities' },
  { href: '#how', label: 'How it works' },
  { href: '#engineering', label: 'Engineering' },
  { href: '#profiles', label: 'Test data' },
  { href: '#api', label: 'API' },
];

export default function Navbar() {
  const [scrolled, setScrolled] = useState(false);
  const [open, setOpen] = useState(false);

  useEffect(() => {
    const onScroll = () => setScrolled(window.scrollY > 8);
    onScroll();
    window.addEventListener('scroll', onScroll, { passive: true });
    return () => window.removeEventListener('scroll', onScroll);
  }, []);

  return (
    <header className={`nav${scrolled ? ' scrolled' : ''}`}>
      <div className="nav-inner">
        <a href="#top" className="brand" aria-label="NexaBank AI home">
          <span className="brand-orb" aria-hidden />
          nexabank<span className="dim" style={{ fontWeight: 500 }}>.ai</span>
        </a>

        <nav className="nav-links" aria-label="Primary">
          {links.map((l) => (
            <a key={l.href} href={l.href} className="pill pill-sm pill-ghost">
              {l.label}
            </a>
          ))}
        </nav>

        <div className="nav-actions">
          <a
            href="https://github.com/UTSAVPANCHAL2006/NexaAI"
            target="_blank"
            rel="noreferrer"
            className="pill pill-sm pill-white hide-sm"
          >
            GitHub <ArrowUpRight size={14} />
          </a>
          <a href="#assistant" className="pill pill-sm pill-blue hide-sm">
            Try the assistant
          </a>
          <button
            className="pill pill-sm pill-white nav-burger"
            aria-label={open ? 'Close menu' : 'Open menu'}
            aria-expanded={open}
            onClick={() => setOpen((v) => !v)}
          >
            {open ? <X size={16} /> : <Menu size={16} />}
          </button>
        </div>
      </div>

      <div className={`nav-sheet${open ? ' open' : ''}`}>
        {links.map((l) => (
          <a key={l.href} href={l.href} onClick={() => setOpen(false)}>
            {l.label}
          </a>
        ))}
      </div>
    </header>
  );
}
