export default function Footer() {
  return (
    <footer className="footer">
      <div className="footer-row">
        <a href="#top" className="brand">
          <span className="brand-orb" aria-hidden />
          nexabank<span className="dim" style={{ fontWeight: 500 }}>.ai</span>
        </a>
        <nav className="footer-links" aria-label="Footer">
          <a href="#assistant">Assistant</a>
          <a href="#capabilities">Capabilities</a>
          <a href="#how">How it works</a>
          <a href="#api">API</a>
          <a href="https://github.com/UTSAVPANCHAL2006/NexaAI" target="_blank" rel="noreferrer">
            GitHub
          </a>
        </nav>
      </div>
      <p className="dim" style={{ fontSize: 13, marginTop: 18 }}>
        A demo on mock banking data. Not a real bank — never enter real card numbers, PINs or OTPs.
      </p>
      <div className="wordmark" aria-hidden>
        nexabank
      </div>
    </footer>
  );
}
