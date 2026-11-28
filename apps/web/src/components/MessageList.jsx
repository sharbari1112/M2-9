/**
 * Conversation turns with Stitch answer / refusal / redirect chrome.
 */
export default function MessageList({ messages, loading }) {
  if (!messages.length && !loading) return null;

  return (
    <div className="messages" aria-live="polite">
      {messages.map((m) =>
        m.role === "assistant" ? (
          <AssistantTurn key={m.id} message={m} />
        ) : (
          <UserTurn key={m.id} message={m} />
        ),
      )}
      {loading ? (
        <div className="loading-card" role="status">
          <div className="loading-dots" aria-hidden="true">
            <span />
            <span />
            <span />
          </div>
          <span className="loading-text">
            Looking up official facts from scheme disclosures…
          </span>
          <span className="loading-tag">Reading source</span>
        </div>
      ) : null}
    </div>
  );
}

function UserTurn({ message }) {
  return (
    <article className="turn user">
      <div className="user-bubble">{message.content}</div>
      <div className="turn-meta">
        <span>{formatTime(message.created_at)}</span>
        <span className="material-symbols-outlined" aria-hidden="true">
          done_all
        </span>
      </div>
    </article>
  );
}

function AssistantTurn({ message }) {
  const type = message.type || "answer";

  if (type === "refusal") {
    return (
      <article className="turn assistant">
        <div className="refusal-card">
          <div className="refusal-rail" aria-hidden="true" />
          <div className="refusal-head">
            <div className="refusal-head-left">
              <span className="material-symbols-outlined" aria-hidden="true">
                policy
              </span>
              <h3 className="refusal-title">
                Compliance directive: fact-only scope
              </h3>
            </div>
          </div>
          <p className="refusal-body">{message.content}</p>
          {message.citation?.url ? (
            <p className="refusal-cite">
              <a
                href={message.citation.url}
                target="_blank"
                rel="noopener noreferrer"
              >
                {message.citation.title || message.citation.url}
              </a>
            </p>
          ) : null}
        </div>
        <div className="turn-meta">
          <span>{formatTime(message.created_at)}</span>
          <span aria-hidden="true">•</span>
          <span>Fiduciary guard engaged</span>
        </div>
      </article>
    );
  }

  if (type === "factsheet_redirect") {
    return (
      <article className="turn assistant">
        <div className="redirect-card">
          <div className="redirect-head">
            <span className="material-symbols-outlined" aria-hidden="true">
              launch
            </span>
            <h3 className="redirect-title">Performance redirect</h3>
            <span className="redirect-sub" aria-hidden="true">
              •
            </span>
            <span className="redirect-sub">External audited portal only</span>
          </div>
          <p className="redirect-body">{message.content}</p>
          {message.citation?.url ? (
            <div className="redirect-cta-box">
              <div className="redirect-cta-copy">
                <strong>Audited returns on Groww</strong>
                <span>
                  {message.citation.title ||
                    "View historical returns on the scheme page"}
                </span>
              </div>
              <a
                className="redirect-cta"
                href={message.citation.url}
                target="_blank"
                rel="noopener noreferrer"
              >
                View on Groww scheme page
                <span className="material-symbols-outlined" aria-hidden="true">
                  arrow_forward
                </span>
              </a>
            </div>
          ) : null}
          {message.footer ? (
            <p className="redirect-footer">{message.footer}</p>
          ) : null}
        </div>
        <div className="turn-meta">
          <span>{formatTime(message.created_at)}</span>
        </div>
      </article>
    );
  }

  return (
    <article className="turn assistant">
      <div className="answer-card">
        <div className="answer-ribbon">
          <div className="answer-ribbon-left">
            <span className="material-symbols-outlined" aria-hidden="true">
              verified
            </span>
            <span className="answer-ribbon-title">
              Statutory metric disclosure
            </span>
            {message.citation?.title ? (
              <>
                <span className="answer-ribbon-sep" aria-hidden="true">
                  •
                </span>
                <span className="answer-ribbon-scheme">
                  {message.citation.title}
                </span>
              </>
            ) : null}
          </div>
          <span className="answer-badge">
            <span className="material-symbols-outlined" aria-hidden="true">
              security
            </span>
            Groww source
          </span>
        </div>
        <div className="answer-body">
          <p>{message.content}</p>
        </div>
        {message.citation || message.footer ? (
          <div className="answer-cite">
            <div className="answer-cite-links">
              {message.citation?.url ? (
                <a
                  href={message.citation.url}
                  target="_blank"
                  rel="noopener noreferrer"
                >
                  Source: {message.citation.title || message.citation.url}
                  <span
                    className="material-symbols-outlined"
                    aria-hidden="true"
                  >
                    open_in_new
                  </span>
                </a>
              ) : null}
              {message.footer ? (
                <p className="answer-footer">{message.footer}</p>
              ) : null}
            </div>
            <span className="answer-verified">
              <span className="material-symbols-outlined" aria-hidden="true">
                verified
              </span>
              Verified disclosure
            </span>
          </div>
        ) : null}
      </div>
      <div className="turn-meta">
        <span>{formatTime(message.created_at)}</span>
      </div>
    </article>
  );
}

function formatTime(iso) {
  if (!iso) return "";
  try {
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return "";
    return d.toLocaleTimeString(undefined, {
      hour: "numeric",
      minute: "2-digit",
    });
  } catch {
    return "";
  }
}
