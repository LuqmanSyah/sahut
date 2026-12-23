import { useLayoutEffect, useRef, useSyncExternalStore } from "react";
import type { Controller } from "../controller";
import {
  blocked,
  countdown,
  lengthOf,
  reconnectLabel,
  statuses,
  tooLong,
  typing,
  typingLabel,
  unread,
} from "../state";
import { History } from "./History";

export function Widget({ chat, root }: { chat: Controller; root: ShadowRoot }) {
  const s = useSyncExternalStore(chat.subscribe, chat.getSnapshot);
  const dialog = useRef<HTMLDialogElement>(null),
    launcher = useRef<HTMLButtonElement>(null),
    input = useRef<HTMLTextAreaElement>(null);
  const count = unread(s);
  const length = lengthOf(s.draft),
    max = s.config?.message_max_chars ?? 500;
  const invalid = tooLong(s),
    locked = s.phase !== "ready",
    disabled = blocked(s) || !!invalid;
  const alert = s.remaining ? s.error : invalid || s.error;
  const focus = () => input.current?.focus();
  useLayoutEffect(() => {
    const node = dialog.current;
    if (!node) return;
    if (!s.open) {
      if (node.open) {
        node.close();
        launcher.current?.focus();
      }
      return;
    }
    const small = matchMedia("(max-width:480px), (max-height:480px)");
    function show() {
      if (!node) return;
      const active = root.activeElement;
      if (node.open) node.close();
      if (small.matches) node.showModal();
      else node.show();
      if (active instanceof HTMLElement && node.contains(active))
        active.focus();
      else input.current?.focus();
    }
    show();
    small.addEventListener("change", show);
    return () => small.removeEventListener("change", show);
  }, [root, s.open]);
  useLayoutEffect(() => {
    const field = input.current;
    if (field && s.open && field.value === s.draft) {
      field.style.height = "auto";
      field.style.height = `${field.scrollHeight + 4}px`;
    }
  }, [s.draft, s.open]);
  return (
    <>
      <button
        type="button"
        ref={launcher}
        className="launcher"
        aria-controls="chat"
        aria-expanded={s.open}
        aria-label={
          !s.open && count
            ? `Tanya toko, ${count} pesan belum dibaca`
            : "Tanya toko"
        }
        onClick={() => chat.toggle(!s.open)}
      >
        <svg
          width="22"
          height="22"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          strokeWidth="2"
          aria-hidden="true"
        >
          <path d="M4 3h16a2 2 0 0 1 2 2v11a2 2 0 0 1-2 2H9l-6 4V5a2 2 0 0 1 1-2Z" />
          <path d="M7 9h10M7 13h6" />
        </svg>
        Tanya toko
        {!s.open && count > 0 && <span className="badge">{count}</span>}
      </button>
      <dialog
        id="chat"
        ref={dialog}
        aria-labelledby="title"
        onCancel={(e) => {
          e.preventDefault();
          chat.toggle(false);
        }}
        onKeyDown={(e) => {
          if (e.key === "Escape" && !e.nativeEvent.isComposing) {
            e.preventDefault();
            chat.toggle(false);
          }
        }}
      >
        <div className="header">
          <div>
            <h2 id="title">Lemari Senja</h2>
            <p>{statuses[s.status]}</p>
            {s.status === "waiting_admin" && s.hours && (
              <p>
                {s.hours.label}
                {!s.hours.is_open && ". Di luar jam kerja."}
              </p>
            )}
          </div>
          <button
            type="button"
            className="close"
            aria-label="Tutup panel"
            onClick={() => chat.toggle(false)}
          >
            ×
          </button>
        </div>
        <div className="sr" aria-live="polite" aria-relevant="additions text">
          <span>{s.announcement}</span>
          <span>{typing(s) ? typingLabel : ""}</span>
          <span>{s.reconnecting ? reconnectLabel : ""}</span>
          <span>{s.status === "resolved" ? statuses.resolved : ""}</span>
        </div>
        <div className="sr" role="alert">
          {alert}
        </div>
        {s.reconnecting && <p className="connection">{reconnectLabel}</p>}
        <History state={s} chat={chat} focus={focus} />
        <div className="footer">
          {!locked &&
            (invalid ||
              (s.error && !s.remaining && s.error !== "Gagal terkirim")) && (
              <p className="error">{invalid || s.error}</p>
            )}
          {s.remaining > 0 && (
            <p className="error">
              Terlalu banyak pesan. Coba lagi dalam {countdown(s.remaining)}.
            </p>
          )}
          {length >= max * 0.8 && (
            <small className="counter">
              {length}/{max}
            </small>
          )}
          <div className="compose">
            <textarea
              ref={input}
              rows={1}
              placeholder="Tulis pertanyaan"
              aria-label="Pesan"
              readOnly={locked}
              aria-disabled={locked}
              aria-invalid={!!invalid}
              value={s.draft}
              onChange={(e) => chat.edit(e.currentTarget.value)}
              onKeyDown={(e) => {
                if (
                  e.key === "Enter" &&
                  !e.shiftKey &&
                  !e.nativeEvent.isComposing
                ) {
                  e.preventDefault();
                  if (!disabled) void chat.send();
                }
              }}
            />
            <button
              type="button"
              className="send"
              aria-disabled={disabled}
              onClick={() => {
                if (!disabled) void chat.send();
              }}
            >
              Kirim
            </button>
          </div>
        </div>
      </dialog>
    </>
  );
}
