import React, { useEffect, useState } from "react";
import { History, ChevronDown, RotateCcw, SquarePen } from "lucide-react";

const date = new Intl.DateTimeFormat("en-IN", {
  timeZone: "Asia/Kolkata",
  day: "numeric",
  month: "short",
  year: "numeric",
  hour: "numeric",
  minute: "2-digit",
});

export function RecentOrders({
  api,
  latest,
  disabled,
  onRepeat,
  onReset,
  open,
  setOpen,
}) {
  const [orders, setOrders] = useState([]);
  const [error, setError] = useState(false);
  const [retry, reload] = useState(0);
  useEffect(() => {
    if (!latest?.order_id) return;
    const controller = new AbortController();
    setError(false);
    api("track_order", { history_limit: 10 }, "POST", controller.signal)
      .then((r) => r.json())
      .then(({ previous = [], ...first }) => {
        if (!controller.signal.aborted)
          setOrders([first, ...previous].slice(0, 10));
      })
      .catch(() => {
        if (!controller.signal.aborted) setError(true);
      });
    return () => controller.abort();
  }, [latest?.order_id, retry, api]);
  return (
    <div className="shrink-0 border-b border-stone-200 pb-3 mb-2">
      <div className="flex items-center justify-between gap-2 flex-wrap">
        <button
          className="flex gap-2 items-center text-sm font-semibold"
          aria-expanded={open}
          onClick={() => setOpen(!open)}
        >
          <History size={17} /> Recent orders{" "}
          {orders.length > 0 && (
            <span className="rounded-full bg-[#edf4e9] px-2">
              {orders.length}
            </span>
          )}
          <ChevronDown size={16} className={open ? "rotate-180" : ""} />
        </button>
        <button className="chip" disabled={disabled} onClick={onReset}>
          <SquarePen size={15} />
          New chat
        </button>
      </div>
      {open && (
        <div
          className="max-h-[30dvh] overflow-auto mt-2 space-y-2"
          aria-label="Recent orders"
        >
          {error ? (
            <button className="underline" onClick={() => reload((n) => n + 1)}>
              Retry loading orders
            </button>
          ) : !latest ? (
            <p>Your last 10 orders will appear here.</p>
          ) : !orders.length ? (
            <p>Loading recent orders…</p>
          ) : (
            orders.map((order) => {
              const status =
                order.order_id === latest.order_id
                  ? latest.status
                  : order.status;
              return (
                <article
                  key={order.order_id}
                  className="rounded-xl bg-[#f6f6ef] p-3"
                >
                  <div className="flex justify-between gap-3">
                    <b>{order.items[0]?.restaurant}</b>
                    <b>₹{order.total}</b>
                  </div>
                  <p>
                    {order.items
                      .map((i) => i.quantity + " × " + i.name)
                      .join(", ")}
                  </p>
                  <div className="flex justify-between items-center gap-2 mt-1">
                    <div className="text-xs text-stone-600">
                      {date.format(order.created_at)} IST ·{" "}
                      {status.replaceAll("_", " ").toLowerCase()}
                    </div>
                    <button
                      className="chip shrink-0"
                      disabled={disabled}
                      onClick={() => onRepeat(order)}
                    >
                      <RotateCcw size={14} />
                      Repeat
                    </button>
                  </div>
                </article>
              );
            })
          )}
        </div>
      )}
    </div>
  );
}
