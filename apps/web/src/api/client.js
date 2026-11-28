/**
 * Thin fetch client for `/api/v1` threads, messages, and meta routes.
 */

const DEFAULT_FALLBACK_EXAMPLES = [
  "What is the expense ratio of HDFC Large Cap Fund Direct Growth?",
  "What is the exit load for HDFC Mid Cap Fund?",
  "What is the minimum SIP amount for HDFC Multi Cap Fund?",
];

const DEFAULT_DISCLAIMER = "Facts-only. No investment advice.";

function apiBase() {
  const raw = import.meta.env.VITE_API_BASE_URL;
  if (raw === undefined || raw === null || String(raw).trim() === "") {
    // Empty → same-origin / Vite proxy during `npm run dev`
    return "";
  }
  return String(raw).replace(/\/$/, "");
}

function url(path) {
  const base = apiBase();
  const p = path.startsWith("/") ? path : `/${path}`;
  return `${base}${p}`;
}

async function request(path, options = {}) {
  const { method = "GET", body, headers = {}, idempotencyKey } = options;
  const init = {
    method,
    headers: {
      Accept: "application/json",
      ...headers,
    },
  };

  if (body !== undefined) {
    init.headers["Content-Type"] = "application/json";
    init.body = JSON.stringify(body);
  }

  if (idempotencyKey) {
    init.headers["Idempotency-Key"] = idempotencyKey;
  }

  let res;
  try {
    res = await fetch(url(path), init);
  } catch (err) {
    const offline = new Error(
      "Cannot reach the API. Is the FastAPI server running on port 8000?",
    );
    offline.cause = err;
    offline.code = "network_error";
    throw offline;
  }

  if (res.status === 204) {
    return null;
  }

  const text = await res.text();
  let data = null;
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      data = { detail: text };
    }
  }

  if (!res.ok) {
    const detail =
      (data && (data.detail || data.message)) ||
      `Request failed (${res.status})`;
    const error = new Error(
      typeof detail === "string" ? detail : JSON.stringify(detail),
    );
    error.status = res.status;
    error.code = res.headers.get("X-Error-Code") || data?.code || null;
    error.body = data;
    throw error;
  }

  return data;
}

export const api = {
  getHealth() {
    return request("/api/v1/health");
  },

  getDisclaimer() {
    return request("/api/v1/meta/disclaimer");
  },

  getSchemes() {
    return request("/api/v1/meta/schemes");
  },

  listThreads() {
    return request("/api/v1/threads");
  },

  createThread(title) {
    return request("/api/v1/threads", {
      method: "POST",
      body: title ? { title } : {},
    });
  },

  renameThread(threadId, title) {
    return request(`/api/v1/threads/${encodeURIComponent(threadId)}`, {
      method: "PATCH",
      body: { title },
    });
  },

  deleteThread(threadId) {
    return request(`/api/v1/threads/${encodeURIComponent(threadId)}`, {
      method: "DELETE",
    });
  },

  listMessages(threadId) {
    return request(`/api/v1/threads/${encodeURIComponent(threadId)}/messages`);
  },

  /**
   * @param {string} threadId
   * @param {string} content
   * @param {{ idempotencyKey?: string }} [opts]
   */
  postMessage(threadId, content, opts = {}) {
    return request(`/api/v1/threads/${encodeURIComponent(threadId)}/messages`, {
      method: "POST",
      body: { content },
      idempotencyKey: opts.idempotencyKey,
    });
  },
};

export { DEFAULT_DISCLAIMER, DEFAULT_FALLBACK_EXAMPLES, apiBase };
