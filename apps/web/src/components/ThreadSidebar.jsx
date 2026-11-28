/**
 * Thread list: create, switch, rename, delete. Reflects server state.
 */
export default function ThreadSidebar({
  threads,
  activeId,
  loading,
  onSelect,
  onCreate,
  onRename,
  onDelete,
  open,
  onClose,
}) {
  return (
    <>
      {open ? (
        <button
          type="button"
          className="sidebar-backdrop"
          aria-label="Close thread list"
          onClick={onClose}
        />
      ) : null}
      <aside
        id="thread-sidebar"
        className={`thread-sidebar${open ? " is-open" : ""}`}
        aria-label="Conversation threads"
      >
        <div className="sidebar-top">
          <button
            type="button"
            className="sidebar-new"
            onClick={() => void onCreate()}
            disabled={loading}
          >
            <span className="material-symbols-outlined" aria-hidden="true">
              add
            </span>
            <span>New Inquiry</span>
          </button>
        </div>

        <div className="sidebar-scroll">
          <p className="sidebar-section-label">Recent Questions</p>
          {threads.length === 0 ? (
            <p className="sidebar-empty">No threads yet. Start a new inquiry.</p>
          ) : (
            <ul className="thread-list">
              {threads.map((t) => {
                const active = t.id === activeId;
                return (
                  <li
                    key={t.id}
                    className={`thread-item${active ? " is-active" : ""}`}
                  >
                    <button
                      type="button"
                      className="thread-select"
                      onClick={() => onSelect(t.id)}
                      aria-current={active ? "true" : undefined}
                    >
                      <span className="thread-title">
                        {t.title || "Untitled"}
                      </span>
                      <span className="thread-meta">
                        {formatUpdated(t.updated_at)}
                      </span>
                    </button>
                    <div className="thread-actions">
                      <button
                        type="button"
                        className="thread-action"
                        title="Rename"
                        aria-label={`Rename ${t.title || "thread"}`}
                        disabled={loading}
                        onClick={(e) => {
                          e.stopPropagation();
                          const next = window.prompt(
                            "Rename thread",
                            t.title || "Untitled",
                          );
                          if (next && next.trim() && next.trim() !== t.title) {
                            void onRename(t.id, next.trim());
                          }
                        }}
                      >
                        <span
                          className="material-symbols-outlined"
                          aria-hidden="true"
                        >
                          edit
                        </span>
                      </button>
                      <button
                        type="button"
                        className="thread-action danger"
                        title="Delete"
                        aria-label={`Delete ${t.title || "thread"}`}
                        disabled={loading}
                        onClick={(e) => {
                          e.stopPropagation();
                          if (
                            window.confirm(
                              `Delete “${t.title || "Untitled"}” and its messages?`,
                            )
                          ) {
                            void onDelete(t.id);
                          }
                        }}
                      >
                        <span
                          className="material-symbols-outlined"
                          aria-hidden="true"
                        >
                          delete
                        </span>
                      </button>
                    </div>
                  </li>
                );
              })}
            </ul>
          )}
        </div>

        <div className="sidebar-footer">
          <p className="sidebar-footer-title">
            <span className="material-symbols-outlined" aria-hidden="true">
              verified
            </span>
            Groww Disclosures Verified
          </p>
          <p>
            Facts from 5 HDFC Direct Growth scheme pages on Groww. No investment
            advice.
          </p>
        </div>
      </aside>
    </>
  );
}

function formatUpdated(iso) {
  if (!iso) return "";
  try {
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return "";
    return d.toLocaleString(undefined, {
      month: "short",
      day: "numeric",
      hour: "2-digit",
      minute: "2-digit",
    });
  } catch {
    return "";
  }
}
