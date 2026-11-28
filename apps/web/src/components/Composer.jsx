import { useEffect, useRef } from "react";

/**
 * Pinned input dock with optional suggested-inquiry chips.
 */
export default function Composer({
  value,
  onChange,
  onSend,
  disabled,
  loading,
  suggestions = [],
  onSuggestion,
}) {
  const ref = useRef(null);
  const canSend = value.trim().length > 0 && !disabled && !loading;

  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 112)}px`;
  }, [value]);

  function handleKeyDown(e) {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      if (canSend) onSend();
    }
  }

  const chips = (suggestions || []).slice(0, 3);

  return (
    <div className="composer-dock">
      <div className="composer-inner">
        {chips.length ? (
          <div className="suggest-row" aria-label="Suggested inquiries">
            <span className="suggest-label">Suggested:</span>
            {chips.map((q) => (
              <button
                key={q}
                type="button"
                className="suggest-chip"
                disabled={disabled || loading}
                title={q}
                onClick={() => {
                  if (onSuggestion) onSuggestion(q);
                  else {
                    onChange(q);
                    onSend();
                  }
                }}
              >
                {shortLabel(q)}
              </button>
            ))}
          </div>
        ) : null}

        <form
          className="composer-form"
          onSubmit={(e) => {
            e.preventDefault();
            if (canSend) onSend();
          }}
        >
          <div className="composer-search-icon" aria-hidden="true">
            <span className="material-symbols-outlined">search</span>
          </div>
          <label htmlFor="chat-input" className="visually-hidden">
            Ask a factual question
          </label>
          <textarea
            id="chat-input"
            ref={ref}
            rows={1}
            value={value}
            onChange={(e) => onChange(e.target.value)}
            onKeyDown={handleKeyDown}
            placeholder="Ask a statutory fact about HDFC Direct Growth schemes…"
            disabled={disabled || loading}
            aria-busy={loading}
          />
          <div className="composer-actions">
            {value ? (
              <button
                type="button"
                className="clear-btn"
                title="Clear input"
                onClick={() => onChange("")}
                disabled={loading}
              >
                <span className="material-symbols-outlined" aria-hidden="true">
                  backspace
                </span>
              </button>
            ) : null}
            <button type="submit" className="send-btn" disabled={!canSend}>
              <span className="label">{loading ? "…" : "Inquire"}</span>
              <span className="material-symbols-outlined" aria-hidden="true">
                arrow_upward
              </span>
            </button>
          </div>
        </form>

        <div className="composer-footnote">
          <p className="composer-footnote-left">
            <span className="dot" aria-hidden="true" />
            <span>
              Factual depository feed. Strictly no forward-looking guidance.
            </span>
          </p>
          <span>
            Press <kbd>Enter</kbd> to submit
          </span>
        </div>
      </div>
    </div>
  );
}

function shortLabel(q) {
  const trimmed = String(q).trim();
  if (trimmed.length <= 36) return trimmed;
  return `${trimmed.slice(0, 33)}…`;
}
