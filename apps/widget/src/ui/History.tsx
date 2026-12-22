import { useEffect, useLayoutEffect, useRef } from "react";
import type { Message } from "../api";
import type { Controller } from "../controller";
import {
  blocked,
  labels,
  type State,
  sources,
  typing,
  typingLabel,
} from "../state";

const time = new Intl.DateTimeFormat("id-ID", {
  hour: "2-digit",
  minute: "2-digit",
});
function Entry({ message: m }: { message: Message }) {
  return (
    <li className={m.sender}>
      <strong
        className={m.sender === "customer" || m.sender === "system" ? "sr" : ""}
      >
        {labels[m.sender]}
      </strong>
      <p>{m.body}</p>
      {m.sources.length > 0 && <small>{sources(m)}</small>}
      <time dateTime={m.created_at}>{time.format(new Date(m.created_at))}</time>
    </li>
  );
}

export function History({
  state: s,
  chat,
  focus,
}: {
  state: State;
  chat: Controller;
  focus: () => void;
}) {
  const list = useRef<HTMLElement>(null);
  const near = useRef(true);
  const previous = useRef(s.pending);
  useLayoutEffect(() => {
    // Riwayat perlu bisa digulir dengan keyboard meski tidak ada tombol.
    if (list.current) list.current.tabIndex = 0;
  }, []);
  useEffect(() => {
    const node = list.current;
    if (
      node &&
      s.open &&
      (near.current || (previous.current !== s.pending && s.pending))
    )
      node.scrollTop = node.scrollHeight;
    previous.current = s.pending;
  }, [s]);
  const empty = !s.messages.length && !s.pending && !s.failed.length;
  return (
    <section
      ref={list}
      className="history"
      aria-label="Riwayat percakapan"
      onScroll={(e) => {
        const node = e.currentTarget;
        near.current =
          node.scrollHeight - node.scrollTop - node.clientHeight < 64;
      }}
    >
      {s.phase === "loading" && (
        <div className="skeleton">
          <span className="sr">Memuat riwayat</span>
        </div>
      )}
      {s.phase === "error" && (
        <>
          <p className="error">{s.error}</p>
          <button
            type="button"
            onClick={() => {
              focus();
              void chat.retry();
            }}
          >
            Coba lagi
          </button>
        </>
      )}
      {s.phase === "ready" && s.config && (
        <>
          {empty && (
            <>
              <strong>Asisten AI</strong>
              <p>{s.config.greeting}</p>
            </>
          )}
          <p className="notice">{s.config.notice}</p>
          {empty &&
            s.config.example_questions.map((q) => (
              <button
                type="button"
                className="example"
                key={q}
                aria-disabled={blocked(s)}
                onClick={() => {
                  if (!blocked(s)) {
                    focus();
                    void chat.send(q);
                  }
                }}
              >
                {q}
              </button>
            ))}
          <ol>
            {s.messages.map((message) => (
              <Entry key={message.seq} message={message} />
            ))}
            {s.failed.map((input) => (
              <li className="failed" key={input.client_message_id}>
                <div className="customer">
                  <span className="sr">Anda</span>
                  <p>{input.body}</p>
                </div>
                <p className="error">Gagal terkirim</p>
                <button
                  type="button"
                  aria-disabled={blocked(s)}
                  onClick={() => {
                    if (!blocked(s)) {
                      focus();
                      void chat.send(input);
                    }
                  }}
                >
                  Kirim ulang
                </button>
              </li>
            ))}
            {s.pending && (
              <li className="customer">
                <span className="sr">Anda</span>
                <p>{s.pending.body}</p>
              </li>
            )}
          </ol>
          {typing(s) && (
            <p className="typing">
              {typingLabel}
              <span aria-hidden="true">...</span>
            </p>
          )}
        </>
      )}
    </section>
  );
}
