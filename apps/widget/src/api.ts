export type Status =
  "ai_active" | "waiting_admin" | "admin_active" | "resolved";
export type Hours = { label: string; is_open: boolean };
export type Config = {
  greeting: string;
  notice: string;
  example_questions: string[];
  message_max_chars: number;
  business_hours: Hours;
};
export type Message = {
  id: string;
  seq: number;
  sender: "customer" | "ai" | "admin" | "system";
  body: string;
  sources: string[];
  created_at: string;
};
export type Input = { client_message_id: string; body: string };
type Conversation = {
  conversation_id: string;
  status: Status;
  business_hours: Hours;
  messages: Message[];
};
type Created = {
  conversation_id: string;
  status: Status;
  token: string;
  message: Message;
};

export class NetworkError extends Error {}
export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
    readonly retryAfter = 60,
  ) {
    super(message);
  }
}

export function record(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}
function strings(value: unknown): value is string[] {
  return (
    Array.isArray(value) && value.every((item) => typeof item === "string")
  );
}
export function positive(value: unknown): value is number {
  return typeof value === "number" && Number.isSafeInteger(value) && value > 0;
}
export function isStatus(value: unknown): value is Status {
  return (
    value === "ai_active" ||
    value === "waiting_admin" ||
    value === "admin_active" ||
    value === "resolved"
  );
}
export function isHours(value: unknown): value is Hours {
  return (
    record(value) &&
    typeof value.label === "string" &&
    typeof value.is_open === "boolean"
  );
}
export function isConfig(v: unknown): v is Config {
  return (
    record(v) &&
    typeof v.greeting === "string" &&
    typeof v.notice === "string" &&
    strings(v.example_questions) &&
    positive(v.message_max_chars) &&
    isHours(v.business_hours)
  );
}
export function isMessage(v: unknown): v is Message {
  return (
    record(v) &&
    typeof v.id === "string" &&
    positive(v.seq) &&
    (v.sender === "customer" ||
      v.sender === "ai" ||
      v.sender === "admin" ||
      v.sender === "system") &&
    typeof v.body === "string" &&
    strings(v.sources) &&
    typeof v.created_at === "string" &&
    Number.isFinite(Date.parse(v.created_at))
  );
}
export function isConversation(v: unknown): v is Conversation {
  return (
    record(v) &&
    typeof v.conversation_id === "string" &&
    isStatus(v.status) &&
    isHours(v.business_hours) &&
    Array.isArray(v.messages) &&
    v.messages.every(isMessage)
  );
}
function isSent(v: unknown): v is { message: Message } {
  return record(v) && isMessage(v.message) && v.message.sender === "customer";
}
export function isCreated(v: unknown): v is Created {
  return (
    record(v) &&
    typeof v.conversation_id === "string" &&
    isStatus(v.status) &&
    typeof v.token === "string" &&
    v.token.length > 0 &&
    isSent(v)
  );
}

async function request<T>(
  path: string,
  valid: (value: unknown) => value is T,
  token?: string,
  input?: Input,
  abort = new AbortController(),
): Promise<T> {
  const timeout = setTimeout(() => abort.abort(), 15000);
  try {
    const headers = new Headers();
    if (token) headers.set("Authorization", `Bearer ${token}`);
    if (input) headers.set("Content-Type", "application/json");
    const response = await fetch(path, {
      credentials: "omit",
      headers,
      method: input ? "POST" : "GET",
      body: JSON.stringify(input),
      signal: abort.signal,
    });
    if (response.status >= 500) throw new NetworkError();
    const data: unknown = await response.json();
    if (response.ok && valid(data)) return data;
    if (!response.ok && record(data) && record(data.error)) {
      const { code, message, retry_after } = data.error;
      const delay = Number(response.headers.get("Retry-After"));
      if (
        typeof code === "string" &&
        typeof message === "string" &&
        (retry_after === undefined || positive(retry_after))
      )
        throw new ApiError(
          response.status,
          code,
          message,
          retry_after ?? (positive(delay) ? delay : 60),
        );
    }
    throw new NetworkError();
  } catch (error) {
    if (error instanceof ApiError) throw error;
    throw new NetworkError();
  } finally {
    clearTimeout(timeout);
  }
}

export function widgetApi(origin: string) {
  const base = `${origin}/api/v1/widget/`;
  return {
    getConfig: () => request(`${base}config`, isConfig),
    createConversation: (input: Input) =>
      request(`${base}conversations`, isCreated, undefined, input),
    getConversation: (token: string, afterSeq: number) =>
      request(
        `${base}conversation?after_seq=${afterSeq}`,
        isConversation,
        token,
      ),
    sendMessage: (token: string, input: Input, abort?: AbortController) =>
      request(`${base}conversation/messages`, isSent, token, input, abort),
  };
}
