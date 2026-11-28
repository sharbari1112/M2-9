/**
 * Sticky chrome: brand + always-visible facts-only disclaimer + sidebar toggle.
 */
export default function Header({ disclaimer, onToggleSidebar, sidebarOpen }) {
  return (
    <header className="app-header">
      <div className="header-left">
        <button
          type="button"
          className="sidebar-toggle"
          aria-expanded={sidebarOpen}
          aria-controls="thread-sidebar"
          onClick={onToggleSidebar}
          title="Threads"
        >
          <span className="material-symbols-outlined" aria-hidden="true">
            menu
          </span>
          <span className="visually-hidden">Threads</span>
        </button>
        <div className="brand-block">
          <h1 className="brand">HDFC Scheme Facts</h1>
          <span className="brand-badge">Direct Growth Schemes (5 Tracked)</span>
        </div>
      </div>
      <div className="header-right">
        <p className="disclaimer-chip" role="note" aria-live="polite">
          <span className="material-symbols-outlined" aria-hidden="true">
            shield
          </span>
          <span className="disclaimer-text">{disclaimer}</span>
          <span className="disclaimer-dot" aria-hidden="true" />
        </p>
      </div>
    </header>
  );
}
