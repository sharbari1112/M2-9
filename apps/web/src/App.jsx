import { useCallback, useEffect, useRef, useState } from "react";
import {
  DEFAULT_DISCLAIMER,
  DEFAULT_FALLBACK_EXAMPLES,
  api,
} from "./api/client.js";
import Header from "./components/Header.jsx";
import Welcome from "./components/Welcome.jsx";
import ExampleQuestions from "./components/ExampleQuestions.jsx";
import MessageList from "./components/MessageList.jsx";
import Composer from "./components/Composer.jsx";
import ThreadSidebar from "./components/ThreadSidebar.jsx";

function chatToMessage(threadId, reply, userContent, userId) {
  const userMsg = {
    id: userId || `local-user-${Date.now()}`,
    thread_id: threadId,
    role: "user",
    content: userContent,
    created_at: new Date().toISOString(),
  };
  const assistantMsg = {
    id: reply.assistant_message_id || `local-asst-${Date.now()}`,
    thread_id: threadId,
    role: "assistant",
    content: reply.text,
    created_at: new Date().toISOString(),
    type: reply.type,
    citation: reply.citation ?? null,
    footer: reply.footer ?? null,
    disclaimer: reply.disclaimer ?? null,
    intent: reply.intent ?? null,
  };
  return [userMsg, assistantMsg];
}

function titleFromContent(content) {
  const trimmed = content.trim().replace(/\s+/g, " ");
  if (trimmed.length <= 42) return trimmed;
  return `${trimmed.slice(0, 39)}…`;
}

function newIdempotencyKey() {
  if (typeof crypto !== "undefined" && crypto.randomUUID) {
    return crypto.randomUUID();
  }
  return `idem-${Date.now()}-${Math.random().toString(16).slice(2)}`;
}

export default function App() {
  const [disclaimer, setDisclaimer] = useState(DEFAULT_DISCLAIMER);
  const [examples, setExamples] = useState(DEFAULT_FALLBACK_EXAMPLES);
  const [threads, setThreads] = useState([]);
  const [threadId, setThreadId] = useState(null);
  const [messages, setMessages] = useState([]);
  const [draft, setDraft] = useState("");
  const [loading, setLoading] = useState(false);
  const [bootstrapping, setBootstrapping] = useState(true);
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [toast, setToast] = useState(null);
  const toastTimer = useRef(null);
  const activeThreadRef = useRef(null);
  const chatScrollRef = useRef(null);

  useEffect(() => {
    activeThreadRef.current = threadId;
  }, [threadId]);

  useEffect(() => {
    const el = chatScrollRef.current;
    if (!el) return;
    el.scrollTop = el.scrollHeight;
  }, [messages, loading, bootstrapping]);

  const showToast = useCallback((text) => {
    setToast(text);
    if (toastTimer.current) window.clearTimeout(toastTimer.current);
    toastTimer.current = window.setTimeout(() => setToast(null), 4200);
  }, []);

  const refreshThreads = useCallback(async () => {
    const list = await api.listThreads();
    setThreads(Array.isArray(list) ? list : []);
    return list;
  }, []);

  const loadMessages = useCallback(async (id) => {
    if (!id) {
      setMessages([]);
      return;
    }
    const msgs = await api.listMessages(id);
    if (activeThreadRef.current !== id) return;
    setMessages(Array.isArray(msgs) ? msgs : []);
  }, []);

  useEffect(() => {
    let cancelled = false;

    async function bootstrap() {
      try {
        const [disc, schemes] = await Promise.all([
          api.getDisclaimer().catch(() => null),
          api.getSchemes().catch(() => null),
        ]);
        if (cancelled) return;
        if (disc?.disclaimer) setDisclaimer(disc.disclaimer);
        if (schemes?.example_questions?.length) {
          setExamples(schemes.example_questions.slice(0, 3));
        }

        let list = await api.listThreads();
        if (cancelled) return;

        if (!list?.length) {
          const created = await api.createThread("New chat");
          list = [created];
        }

        setThreads(list);
        const first = list[0];
        setThreadId(first.id);
        const msgs = await api.listMessages(first.id);
        if (cancelled) return;
        setMessages(Array.isArray(msgs) ? msgs : []);
      } catch (err) {
        if (!cancelled) {
          showToast(
            err.message ||
              "Cannot reach the API. Start FastAPI on port 8000, then refresh.",
          );
        }
      } finally {
        if (!cancelled) setBootstrapping(false);
      }
    }

    void bootstrap();
    return () => {
      cancelled = true;
      if (toastTimer.current) window.clearTimeout(toastTimer.current);
    };
  }, [showToast]);

  const selectThread = useCallback(
    async (id) => {
      if (!id || id === threadId) {
        setSidebarOpen(false);
        return;
      }
      setThreadId(id);
      setDraft("");
      setSidebarOpen(false);
      setLoading(true);
      try {
        await loadMessages(id);
      } catch (err) {
        showToast(err.message || "Failed to load messages.");
      } finally {
        setLoading(false);
      }
    },
    [threadId, loadMessages, showToast],
  );

  const createThread = useCallback(async () => {
    setLoading(true);
    try {
      const created = await api.createThread("New chat");
      setThreads((prev) => [created, ...prev.filter((t) => t.id !== created.id)]);
      setThreadId(created.id);
      setMessages([]);
      setDraft("");
      setSidebarOpen(false);
    } catch (err) {
      showToast(err.message || "Could not create thread.");
    } finally {
      setLoading(false);
    }
  }, [showToast]);

  const renameThread = useCallback(
    async (id, title) => {
      try {
        const updated = await api.renameThread(id, title);
        setThreads((prev) =>
          prev.map((t) => (t.id === id ? { ...t, ...updated } : t)),
        );
      } catch (err) {
        showToast(err.message || "Could not rename thread.");
      }
    },
    [showToast],
  );

  const deleteThread = useCallback(
    async (id) => {
      const wasActive = id === activeThreadRef.current;
      setLoading(true);
      try {
        await api.deleteThread(id);
        let remaining = await api.listThreads();
        remaining = Array.isArray(remaining) ? remaining : [];
        if (remaining.length === 0) {
          const created = await api.createThread("New chat");
          remaining = [created];
        }
        setThreads(remaining);
        if (wasActive) {
          const nextId = remaining[0].id;
          setThreadId(nextId);
          setDraft("");
          await loadMessages(nextId);
        }
        setSidebarOpen(false);
      } catch (err) {
        showToast(err.message || "Could not delete thread.");
      } finally {
        setLoading(false);
      }
    },
    [loadMessages, showToast],
  );

  const sendContent = useCallback(
    async (raw) => {
      const content = raw.trim();
      if (!content || loading || bootstrapping) return;

      let id = threadId;
      setLoading(true);
      setDraft("");

      const tempUserId = `local-user-${Date.now()}`;
      const optimisticUser = {
        id: tempUserId,
        thread_id: id || "pending",
        role: "user",
        content,
        created_at: new Date().toISOString(),
      };
      setMessages((prev) => [...prev, optimisticUser]);

      try {
        if (!id) {
          const created = await api.createThread(
            titleFromContent(content) || "New chat",
          );
          id = created.id;
          setThreadId(id);
          setThreads((prev) => [created, ...prev.filter((t) => t.id !== id)]);
        }

        const reply = await api.postMessage(id, content, {
          idempotencyKey: newIdempotencyKey(),
        });
        const [userMsg, assistantMsg] = chatToMessage(
          id,
          reply,
          content,
          reply.user_message_id,
        );

        if (activeThreadRef.current === id) {
          setMessages((prev) => {
            const withoutTemp = prev.filter((m) => m.id !== tempUserId);
            const hasAsst = withoutTemp.some((m) => m.id === assistantMsg.id);
            if (hasAsst) return withoutTemp;
            return [...withoutTemp, userMsg, assistantMsg];
          });
        }

        try {
          const list = await api.listThreads();
          const current = (list || []).find((t) => t.id === id);
          if (!current || current.title === "New chat") {
            const updated = await api.renameThread(
              id,
              titleFromContent(content),
            );
            setThreads((prev) => {
              const rest = prev.filter((t) => t.id !== id);
              return [{ ...updated }, ...rest];
            });
          } else {
            setThreads(Array.isArray(list) ? list : []);
          }
        } catch {
          await refreshThreads().catch(() => {});
        }
      } catch (err) {
        setMessages((prev) => prev.filter((m) => m.id !== tempUserId));
        setDraft(content);
        showToast(err.message || "Failed to send message.");
      } finally {
        setLoading(false);
      }
    },
    [threadId, loading, bootstrapping, refreshThreads, showToast],
  );

  const showWelcome = !bootstrapping && messages.length === 0 && !loading;
  const activeThread = threads.find((t) => t.id === threadId);
  const focusTitle = activeThread?.title || "New inquiry";

  return (
    <div className="app-shell">
      <Header
        disclaimer={disclaimer}
        onToggleSidebar={() => setSidebarOpen((v) => !v)}
        sidebarOpen={sidebarOpen}
      />
      <div className="app-body">
        <ThreadSidebar
          threads={threads}
          activeId={threadId}
          loading={loading || bootstrapping}
          open={sidebarOpen}
          onClose={() => setSidebarOpen(false)}
          onSelect={(id) => void selectThread(id)}
          onCreate={() => void createThread()}
          onRename={(id, title) => void renameThread(id, title)}
          onDelete={(id) => void deleteThread(id)}
        />
        <main className="main-pane">
          <div className="focus-bar">
            <div className="focus-bar-inner">
              <div className="focus-left">
                <span className="focus-label">Current focus</span>
                <div className="focus-chip">
                  <span className="focus-chip-dot" aria-hidden="true" />
                  <span className="focus-chip-text">{focusTitle}</span>
                </div>
              </div>
            </div>
          </div>

          <div className="chat-scroll" ref={chatScrollRef}>
            <div className="chat-column">
              {bootstrapping ? (
                <p className="boot-status" role="status">
                  Loading conversations…
                </p>
              ) : null}

              {showWelcome ? (
                <>
                  <Welcome />
                  <ExampleQuestions
                    questions={examples}
                    disabled={loading || bootstrapping}
                    onSelect={(q) => {
                      setDraft(q);
                      void sendContent(q);
                    }}
                  />
                </>
              ) : (
                <MessageList messages={messages} loading={loading} />
              )}

              {showWelcome && loading ? (
                <div className="loading-card" role="status">
                  <div className="loading-dots" aria-hidden="true">
                    <span />
                    <span />
                    <span />
                  </div>
                  <span className="loading-text">
                    Looking up official facts…
                  </span>
                  <span className="loading-tag">Reading source</span>
                </div>
              ) : null}
            </div>
          </div>

          <Composer
            value={draft}
            onChange={setDraft}
            onSend={() => void sendContent(draft)}
            loading={loading || bootstrapping}
            suggestions={
              !bootstrapping && !showWelcome ? examples : []
            }
            onSuggestion={(q) => {
              setDraft(q);
              void sendContent(q);
            }}
          />
        </main>
      </div>
      {toast ? (
        <div className="toast" role="alert">
          {toast}
        </div>
      ) : null}
    </div>
  );
}
