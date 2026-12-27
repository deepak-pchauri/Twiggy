import { RecentOrders } from "./RecentOrders";
import { Group } from "./Group";
import { Picks } from "./Picks";
import { Delivery } from "./Delivery";
import { read } from "./stream";
import { useDictation } from "./useDictation";
import React, { useState, useEffect, useRef } from "react";
import { createRoot } from "react-dom/client";
import {
  Sparkles,
  UserRound,
  ShoppingBag,
  Plus,
  Minus,
  Trash2,
  Mic,
  Square,
  ArrowUp,
  Clock,
  Flame,
  Leaf,
  History,
  Volume2,
  VolumeX,
  X,
  Utensils,
} from "lucide-react";
import "./style.css";

async function api(path, body, method, signal, invite) {
  const r = await fetch("/api/" + path, {
    method: method || (body ? "POST" : "GET"),
    headers: {
      "Content-Type": "application/json",
      ...(invite ? { "X-Group-Invite": invite } : {}),
      Authorization: "Bearer " + localStorage.twiggyToken,
    },
    body: JSON.stringify(body),
    signal,
  });
  if (!r.ok) {
    if (r.status === 401 && localStorage.twiggyToken) {
      delete localStorage.twiggyToken;
      location.reload();
    }
    const d = await r.json();
    throw Error(
      typeof d.detail === "string"
        ? d.detail
        : d.detail?.[0]?.msg || "Please check your details",
    );
  }
  return r;
}
function Profile({ profile, close }) {
  const [opts, set] = useState(null),
    [login, toggle] = useState(false),
    [error, warn] = useState(""),
    [loading, wait] = useState(false);
  useEffect(() => {
    api("options")
      .then((r) => r.json())
      .then(set)
      .catch((e) => warn(e.message));
  }, []);
  async function submit(e) {
    e.preventDefault();
    wait(true);
    const f = new FormData(e.target),
      { email, password, ...p } = Object.fromEntries(f);
    p.allergens = f.getAll("allergens");
    for (const k of ["budget", "lat", "lng"])
      if (p[k]) p[k] = Number(p[k]);
      else delete p[k];
    try {
      if (profile) await api("profile", { ...profile, ...p }, "PUT");
      else
        localStorage.twiggyToken = (
          await (
            await api(login ? "login" : "signup", {
              email,
              password,
              ...(login ? {} : { profile: p }),
            })
          ).json()
        ).token;
      location.reload();
    } catch (e) {
      warn(e.message);
      wait(false);
    }
  }
  return (
    <div className="fixed inset-0 bg-black/40 z-20 grid place-items-center p-4 backdrop-blur-sm">
      <form
        className="bg-white p-7 rounded-3xl w-full max-w-md max-h-[94dvh] overflow-auto space-y-4"
        onSubmit={submit}
      >
        <div className="flex justify-between">
          <h2>
            {profile
              ? "Food preferences"
              : login
                ? "Welcome back"
                : "Set your table"}
          </h2>
          {profile && (
            <button type="button" onClick={close}>
              <X />
            </button>
          )}
        </div>
        {!profile && (
          <>
            <input required name="email" type="email" placeholder="Email" />
            <input
              required
              type="password"
              name="password"
              minLength="8"
              placeholder="Password · 8+ characters"
            />
          </>
        )}
        {!login && opts && (
          <>
            <div className="flex gap-3">
              {(profile ? ["diet"] : ["city", "diet"]).map((k) => (
                <label key={k} className="flex-1 capitalize">
                  {k}
                  <select name={k} defaultValue={profile?.[k]}>
                    {opts[k === "city" ? "cities" : "diets"].map((v) => (
                      <option key={v}>{v}</option>
                    ))}
                  </select>
                </label>
              ))}
            </div>
            {!profile && (
              <input
                required
                name="address"
                placeholder="Home address including your area"
                maxLength={200}
              />
            )}
            <label>
              Default budget in ₹
              <input
                required
                type="number"
                name="budget"
                min="1"
                defaultValue={profile?.budget || 500}
              />
            </label>
            <p>Allergies</p>
            <div className="flex gap-2 flex-wrap">
              {opts.allergens.map((a) => (
                <label className="chip has-checked:bg-orange-100" key={a}>
                  <input
                    name="allergens"
                    type="checkbox"
                    value={a}
                    defaultChecked={profile?.allergens.includes(a)}
                  />{" "}
                  {a.replace("_", " ")}
                </label>
              ))}
            </div>
          </>
        )}
        {error && <p className="text-red-700">{error}</p>}
        <button disabled={!opts || loading} className="primary w-full">
          {profile
            ? "Save and clear cart"
            : login
              ? "Log in"
              : "Create account"}
        </button>
        <button
          className="w-full"
          type="button"
          onClick={() => {
            if (profile) {
              delete localStorage.twiggyToken;
              location.reload();
            } else toggle(!login);
          }}
        >
          {profile
            ? "Sign out"
            : login
              ? "Create an account"
              : "Log in instead"}
        </button>
      </form>
    </div>
  );
}

function App() {
  const [p, profile] = useState(),
    [edit, show] = useState(false),
    [cart, setCart] = useState({ items: [], total: 0 }),
    [editing, setEditing] = useState(false),
    [addressIssue, setAddressIssue] = useState(""),
    [cartNotice, notifyCart] = useState(""),
    [order, setOrder] = useState(),
    [msgs, setMsgs] = useState([]),
    [input, type] = useState(""),
    [busy, lock] = useState(false),
    [voice, speak] = useState(false);
  const invite = new URLSearchParams(location.hash.slice(1)).get("invite");
  const [group, setGroup] = useState(null);
  const [recentOpen, setRecentOpen] = useState(false);
  const [showPicks, togglePicks] = useState(false);
  const guest = invite && !group?.host;
  const groupRevision = useRef(null);
  useEffect(() => {
    if (
      group?.host &&
      groupRevision.current !== null &&
      group.revision !== groupRevision.current
    ) {
      setMsgs((old) =>
        old.at(-1)?.text?.includes("Reply “yes”")
          ? [
              ...old,
              {
                trace:
                  "Group cart changed · Review the new total before confirming",
              },
            ]
          : old,
      );
    }
    groupRevision.current = group?.host ? group.revision : null;
  }, [group]);
  const dictation = useDictation(input, type);
  const addressTrigger = useRef();
  const end = useRef(),
    last = useRef("");
  function append(m) {
    setMsgs((prev) => [...prev, m]);
  }
  useEffect(() => {
    if (!localStorage.twiggyToken) return;
    api("profile")
      .then((r) => r.json())
      .then(profile)
      .catch((e) => append({ text: e.message }));
    const controller = new AbortController();
    async function listen() {
      while (!controller.signal.aborted) {
        try {
          await read(
            await api("events", undefined, "GET", controller.signal, invite),
            ({ cart, order, group }) => {
              setGroup(group || null);
              updateCart(cart);
              setOrder(order);
              if (order && last.current !== order.order_id + order.status) {
                last.current = order.order_id + order.status;
                append({
                  trace: "Order update · " + order.status.replaceAll("_", " "),
                });
              }
            },
          );
        } catch (e) {
          if (controller.signal.aborted) return;
        }
        await new Promise((r) => setTimeout(r, 2500));
      }
    }
    listen();
    return () => controller.abort();
  }, []);
  useEffect(() => {
    // Some browsers return a Promise. React effects must not return it as cleanup.
    end.current?.scrollIntoView?.({ block: "nearest" });
  }, [msgs]);
  function updateCart(next) {
    setCart((prev) => (prev.revision > next.revision ? prev : next));
  }
  async function changeQuantity(item, delta) {
    if (busy || editing) return;
    const quantity = item.quantity + delta;
    if (quantity < 0 || quantity > 99) return;
    setEditing(true);
    notifyCart("");
    try {
      const response = await api("add_to_cart", {
        dish_id: item.id,
        revision: cart.revision,
        ...(quantity ? { mode: "set", quantity } : { mode: "remove" }),
      });
      const next = await response.json();
      updateCart(next);
      const note = quantity
        ? item.name + " × " + quantity
        : item.name + " removed";
      append({ trace: note + " · ₹" + next.total });
      notifyCart(
        next.items.length
          ? "Cart updated. Review again before confirming."
          : "",
      );
    } catch (error) {
      notifyCart(error.message);
    } finally {
      setEditing(false);
    }
  }
  async function newChat() {
    lock(true);
    try {
      await api("chat/new", {});
      window.speechSynthesis?.cancel();
      dictation.clear();
      setMsgs([]);
      type("");
      setRecentOpen(false);
      togglePicks(false);
      notifyCart(cart.total ? "New chat started. Your cart is saved." : "");
    } catch (e) {
      append({ text: e.message });
    } finally {
      lock(false);
    }
  }
  function repeatOrder(order) {
    if (
      cart.total &&
      !window.confirm(
        "Replace your current cart with this order? You’ll review current prices and delivery details before placing it.",
      )
    )
      return;
    send("Repeat order from " + order.items[0].restaurant, {
      order_id: order.order_id,
      revision: cart.revision,
      allow_replace: cart.total > 0,
    });
  }
  async function send(text, repeat) {
    if (!text.trim() || busy || editing || !p || dictation.active) return;
    dictation.clear();
    setRecentOpen(false);
    togglePicks(false);
    notifyCart("");
    lock(true);
    type("");
    append({ mine: true, text });
    let reply = "",
      key = Date.now();
    try {
      await read(
        await api(
          "chat",
          { message: text, repeat },
          "POST",
          undefined,
          guest ? invite : null,
        ),
        (e) => {
          if (e.notice) append({ trace: e.notice });
          if (e.tool)
            append({
              trace:
                e.tool.replaceAll("_", " ") +
                " → " +
                (e.tool === "search_restaurants"
                  ? e.result + " matches"
                  : typeof e.result === "number"
                    ? "₹" + e.result
                    : e.result),
              args: e.args,
            });
          if (e.word || e.error) {
            reply += e.word || e.error;
            const message = {
              key,
              text:
                guest && reply.includes("Deliver to ")
                  ? reply.split("Deliver to ")[0] +
                    "Use Move my cart to group to share these dishes."
                  : reply,
            };
            setMsgs((old) =>
              old.at(-1)?.key === key
                ? [...old.slice(0, -1), message]
                : [...old, message],
            );
          }
        },
      );
      if (voice && !guest)
        speechSynthesis.speak(new SpeechSynthesisUtterance(reply));
    } catch (e) {
      append({ text: e.message });
    } finally {
      lock(false);
    }
  }
  async function addPick(dish) {
    setEditing(true);
    try {
      const response = await api("add_to_cart", {
        dish_id: dish.id,
        revision: cart.revision,
      });
      updateCart(await response.json());
      notifyCart(dish.name + " added. Review your cart before confirming.");
      if (msgs.length)
        append({ trace: dish.name + " added · Review again to confirm." });
    } catch (e) {
      notifyCart(e.message);
    } finally {
      setEditing(false);
    }
  }
  const inConversation = msgs.some((message) => message.mine);
  const hour = Number(
    new Date().toLocaleString("en-GB", {
      timeZone: "Asia/Kolkata",
      hour: "2-digit",
      hourCycle: "h23",
    }),
  );
  const suggestions = [
    [Flame, "Spicy veg under ₹300"],
    [
      Leaf,
      hour < 11
        ? "Light breakfast"
        : hour < 16
          ? "Light lunch"
          : "Light dinner",
    ],
    [History, "My usual"],
  ];
  return (
    <div className="max-w-[1190px] mx-auto px-4 md:px-8">
      <header className="flex items-center gap-2 sm:gap-5 min-h-21 py-3 flex-wrap">
        <div className="flex items-center gap-2 text-2xl tracking-tight font-bold mr-auto">
          <span className="logo">
            <Sparkles size={21} />
          </span>
          twiggy <i className="font-serif font-normal">genie</i>
        </div>
        {p && (
          <div className="order-last w-full sm:order-none sm:w-auto min-w-0">
            <Delivery
              triggerRef={addressTrigger}
              onIssue={setAddressIssue}
              api={api}
              profile={p}
              cart={cart}
              disabled={busy || editing}
              onChange={(next) => {
                profile(next);
                if (next.city !== p.city) setCart({ items: [], total: 0 });
                notifyCart("");
                append({
                  trace:
                    "Delivering to " +
                    next.address +
                    ", " +
                    next.city +
                    (cart.total && next.city === p.city
                      ? " · Review your cart again"
                      : ""),
                });
              }}
            />
          </div>
        )}
        <button
          disabled={!p || busy || editing}
          className="chip"
          onClick={() => show(true)}
        >
          <UserRound size={16} />
          Profile
        </button>
      </header>
      <main className="grid gap-5 md:grid-cols-[1fr_325px]">
        <section className="panel flex flex-col h-[72dvh] md:h-[calc(100dvh-116px)]">
          <RecentOrders
            api={api}
            latest={order}
            open={recentOpen}
            setOpen={setRecentOpen}
            disabled={!p || busy || editing || dictation.active}
            onRepeat={repeatOrder}
            onReset={newChat}
          />
          <div className="flex-1 overflow-auto">
            {!inConversation && (
              <div className="pt-[3%] px-[4%]">
                <small>
                  <Sparkles size={15} /> FOOD ASSISTANT
                </small>
                <h1>
                  What are you
                  <br />
                  craving <i>today?</i>
                </h1>
                <p>Tell me a dish, a budget or how soon you want to eat.</p>
                <div className="flex flex-wrap gap-2 mt-6">
                  {suggestions.map(([Icon, label]) => (
                    <button
                      className="chip"
                      key={label}
                      onClick={() => send(label)}
                    >
                      <Icon size={17} />
                      {label}
                    </button>
                  ))}
                </div>
              </div>
            )}
            <div aria-live="polite">
              {msgs.map((m, i) =>
                m.trace ? (
                  <details key={i}>
                    <summary>{m.trace}</summary>
                    {m.args &&
                      Object.entries(m.args).map(([k, v]) => (
                        <div key={k}>
                          {k} · {String(v)}
                        </div>
                      ))}
                  </details>
                ) : (
                  <div key={i} className={"bubble " + (m.mine ? "mine" : "")}>
                    {m.text}
                  </div>
                ),
              )}
            </div>
            {inConversation && (
              <button className="chip" onClick={() => togglePicks(!showPicks)}>
                {showPicks ? "Hide picks" : "Picks for you"}
              </button>
            )}
            {p &&
              cart.revision !== undefined &&
              (!inConversation || showPicks) && (
                <Picks
                  api={api}
                  city={p.city}
                  revision={cart.revision}
                  restaurant={guest ? group?.restaurant_id : null}
                  add={addPick}
                  disabled={editing || busy || !!addressIssue}
                />
              )}
            {busy && <p>Genie is working…</p>}
            <div ref={end} />
          </div>
          {!editing &&
            !busy &&
            msgs.at(-1)?.text?.includes("Reply “switch”") && (
              <div className="flex gap-2 my-2">
                <button className="primary" onClick={() => send("switch")}>
                  Switch cart
                </button>
                <button className="chip" onClick={() => send("no")}>
                  Keep current cart
                </button>
              </div>
            )}
          {!guest &&
            !addressIssue &&
            !editing &&
            !busy &&
            msgs.at(-1)?.text?.includes("Reply “yes”") && (
              <div className="flex flex-wrap gap-2 my-2">
                <button className="primary" onClick={() => send("yes")}>
                  Yes, confirm delivery
                </button>
                <button
                  className="chip"
                  onClick={() => addressTrigger.current?.click()}
                >
                  Change address
                </button>
                <button className="chip" onClick={() => send("no")}>
                  No thanks
                </button>
              </div>
            )}
          <p role="status" className="pt-2">
            {dictation.status}
          </p>
          <form
            className="flex items-center gap-3 rounded-2xl border border-stone-200 p-2 mt-3"
            onSubmit={(e) => {
              e.preventDefault();
              send(input);
            }}
          >
            <input
              className="flex-1 min-w-0 !border-none"
              placeholder="Ask Genie for a dish…"
              value={input}
              readOnly={dictation.active}
              onChange={(e) => {
                dictation.clear();
                type(e.target.value);
              }}
              maxLength={500}
            />
            <button
              type="button"
              title={dictation.active ? "Stop dictation" : "Dictate"}
              aria-label={dictation.active ? "Stop dictation" : "Dictate"}
              aria-pressed={dictation.active}
              className={
                dictation.active
                  ? "p-2 rounded-full bg-red-100 text-red-700"
                  : "p-2"
              }
              disabled={busy}
              onClick={dictation.toggle}
            >
              {dictation.active ? (
                <Square size={18} fill="currentColor" />
              ) : (
                <Mic size={20} />
              )}
            </button>
            <button
              type="submit"
              disabled={busy || editing || dictation.active}
              title="Send"
              className="primary"
            >
              <ArrowUp size={20} />
            </button>
          </form>
        </section>
        <aside className="panel self-start space-y-5">
          {p && (
            <Group
              group={group}
              api={api}
              invite={invite}
              cart={cart}
              disabled={busy || editing}
              onCart={updateCart}
            />
          )}
          <div className="flex justify-between">
            <h2>{guest ? "Your dishes" : "Your cart"}</h2>
            <ShoppingBag />
          </div>
          <div className="bg-[#f4f5eb] p-4 rounded-2xl">
            {addressIssue ? (
              <div role="alert">
                <p className="text-red-700 mb-2">{addressIssue}</p>
                <button
                  className="primary"
                  disabled={busy || editing}
                  onClick={() => addressTrigger.current?.click()}
                >
                  Choose delivery address
                </button>
              </div>
            ) : (
              <b>{p?.address}</b>
            )}
            <p>
              {p?.city} · {p?.diet} · ₹{p?.budget} budget
            </p>
            {!!p?.allergens.length && <p>Avoid {p.allergens.join(", ")}</p>}
          </div>
          {!cart.items.length && (
            <div className="text-center py-7">
              <Utensils className="mx-auto mb-3 text-stone-400" />
              <p>Your cart is empty</p>
            </div>
          )}
          {cart.items.map((i) => (
            <div key={i.id}>
              <div className="flex justify-between gap-2">
                <b>{i.name}</b>
                <b className="tabular-nums">₹{i.quantity * i.price}</b>
              </div>
              <p>
                {i.restaurant} · Spice {i.spice_level}/5
              </p>
              <div className="mt-3 flex items-center justify-between">
                <p>₹{i.price} each</p>
                <div
                  role="group"
                  aria-label={i.name + " quantity"}
                  className="flex items-center rounded-xl border border-[#cad7cb] bg-[#f4f5eb]"
                >
                  <button
                    type="button"
                    className="grid size-10 place-items-center rounded-xl hover:bg-white"
                    disabled={busy || editing}
                    aria-label={
                      (i.quantity === 1 ? "Remove " : "Decrease quantity of ") +
                      i.name
                    }
                    onClick={() => changeQuantity(i, -1)}
                  >
                    {i.quantity === 1 ? (
                      <Trash2 size={16} />
                    ) : (
                      <Minus size={17} />
                    )}
                  </button>
                  <output className="min-w-7 text-center font-bold tabular-nums">
                    {i.quantity}
                  </output>
                  <button
                    type="button"
                    className="grid size-10 place-items-center rounded-xl hover:bg-white"
                    disabled={busy || editing || i.quantity >= 99}
                    aria-label={"Increase quantity of " + i.name}
                    onClick={() => changeQuantity(i, 1)}
                  >
                    <Plus size={17} />
                  </button>
                </div>
              </div>
            </div>
          ))}
          <div className="flex justify-between border-t border-stone-200 pt-4 font-bold">
            Total <span aria-live="polite">₹{cart.total}</span>
          </div>
          {cartNotice && <p role="status">{cartNotice}</p>}
          {!!cart.total && (
            <p className="flex items-center gap-2">
              <Clock size={15} />
              {cart.eta_minutes} min estimated
            </p>
          )}
          <button
            className="primary w-full"
            disabled={
              !!guest || !!addressIssue || !cart.total || busy || editing
            }
            onClick={() => send("preview")}
          >
            {guest ? "Host reviews group order" : "Review order"}
          </button>
          {!!cart.total && (
            <button className="w-full" onClick={() => send("clear")}>
              Clear cart
            </button>
          )}
          {order && (
            <div className="bg-orange-50 rounded-xl p-3">
              <small>LAST ORDER · ₹{order.total}</small>
              {order.status.replaceAll("_", " ")}
              {["PLACED", "ACCEPTED"].includes(order.status) && (
                <button
                  className="block underline"
                  onClick={() => send("cancel")}
                >
                  Cancel order
                </button>
              )}
            </div>
          )}
          <button
            className="flex items-center gap-2 text-sm"
            onClick={() => speak(!voice)}
          >
            {voice ? <Volume2 size={17} /> : <VolumeX size={17} />}Read replies
            aloud
          </button>
          <button
            className="chip"
            disabled={busy || editing || dictation.active}
            onClick={() => setRecentOpen(true)}
          >
            <History size={17} /> Order history
          </button>

          <p>Simulation only · No payments</p>
        </aside>
      </main>
      {(!localStorage.twiggyToken || edit) && (
        <Profile profile={p} close={() => show(false)} />
      )}
    </div>
  );
}
createRoot(document.getElementById("root")).render(<App />);
