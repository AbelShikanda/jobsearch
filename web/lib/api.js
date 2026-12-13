/* Fetch wrapper for the local LeadForge API. */

const WORKSPACE_KEY = "lf-workspace-id";

export class ApiError extends Error {
  constructor(message, { status = 0, code = "", details = null } = {}) {
    super(message || "Request failed");
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

export function getWorkspaceId() {
  try {
    return window.localStorage.getItem(WORKSPACE_KEY) || "";
  } catch (error) {
    return "";
  }
}

export function setWorkspaceId(workspaceId) {
  try {
    if (workspaceId) window.localStorage.setItem(WORKSPACE_KEY, workspaceId);
    else window.localStorage.removeItem(WORKSPACE_KEY);
  } catch (error) {
    /* Storage can be blocked; the server defaults to the seeded workspace. */
  }
}

export async function api(path, options = {}) {
  const {
    method = "GET",
    body = null,
    workspaceId = null,
    timeout = 30000,
    signal = null,
  } = options;

  const controller = new AbortController();
  const timer = window.setTimeout(() => controller.abort(), timeout);
  const abort = () => controller.abort();
  if (signal) signal.addEventListener("abort", abort, { once: true });

  const headers = { Accept: "application/json" };
  if (body !== null && body !== undefined) {
    headers["Content-Type"] = "application/json";
  }
  const workspace = workspaceId == null ? getWorkspaceId() : workspaceId;
  if (workspace) headers["X-Workspace-Id"] = workspace;

  try {
    const response = await fetch(path, {
      method,
      headers,
      body: body === null || body === undefined ? undefined : JSON.stringify(body),
      credentials: "same-origin",
      signal: controller.signal,
    });

    const text = await response.text();
    let payload = {};
    if (text) {
      try {
        payload = JSON.parse(text);
      } catch (error) {
        payload = { error: text };
      }
    }

    if (!response.ok) {
      throw new ApiError(
        payload.error || `Request failed (${response.status})`,
        {
          status: response.status,
          code: payload.code || "",
          details: payload.details || null,
        },
      );
    }
    return payload;
  } catch (error) {
    if (error.name === "AbortError") {
      throw new ApiError("The request timed out. Is the local server running?", {
        code: "TIMEOUT",
      });
    }
    if (error instanceof ApiError) throw error;
    throw new ApiError(error.message || "Network request failed", {
      code: "NETWORK_ERROR",
    });
  } finally {
    window.clearTimeout(timer);
    if (signal) signal.removeEventListener("abort", abort);
  }
}
