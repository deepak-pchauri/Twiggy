import React, { useState, useEffect } from "react";
import { Users, Copy, Plus } from "lucide-react";

export function Group({ api, group, invite, cart, disabled, onCart }) {
  const [link, setLink] = useState("");
  const [name, setName] = useState("");
  const [status, setStatus] = useState("");
  const [pending, setPending] = useState(false);
  const [menu, setMenu] = useState(null);
  useEffect(() => {
    if (!group) {
      setLink("");
      setStatus("");
    }
  }, [group?.expires]);
  useEffect(() => setMenu(null), [group?.restaurant_id]);
  const blocked = disabled || pending;
  async function action(fn) {
    setPending(true);
    setStatus("");
    try {
      await fn();
    } catch (e) {
      setStatus(e.message);
    } finally {
      setPending(false);
    }
  }
  async function share() {
    const data = await (await api("group/invite", {})).json();
    const url = location.origin + "/#invite=" + data.invite;
    setLink(url);
    try {
      await navigator.clipboard.writeText(url);
      setStatus("Group link copied.");
    } catch {
      setStatus("Select the link below to copy it.");
    }
  }
  async function contribute() {
    await api("group/contribute", {
      invite,
      name: name.trim() || "Guest",
      revision: cart.revision,
    });
    onCart(await (await api("view_cart", {})).json());
    setStatus("Added to the group. You can contribute again.");
  }
  function exit() {
    history.replaceState(null, "", location.pathname);
    location.reload();
  }
  const guest = invite && !group?.host;
  if (!invite && !group && !link && !status)
    return (
      <button disabled={blocked} className="chip" onClick={() => action(share)}>
        <Users size={17} />
        Invite friends
      </button>
    );
  return (
    <section
      className="rounded-2xl bg-[#f3f5eb] p-4 space-y-3 text-sm"
      aria-label="Group order"
    >
      <div className="flex items-center gap-2 font-bold">
        <Users size={18} />
        Group order
        {group?.participants && (
          <span className="ml-auto text-xs text-green-800">● Live</span>
        )}
      </div>
      {group?.error && <p role="alert">{group.error}</p>}
      {group?.participants && (
        <>
          <b className="block">
            {group.restaurant || "First dish sets the restaurant"} ·{" "}
            {group.city}
          </b>
          {group.participants.map((member, index) => (
            <div key={index} className="border-b border-black/10 pb-2">
              <div className="flex justify-between gap-2">
                <b className="break-all">
                  {member.name}
                  {member.mine ? " (you)" : ""}
                </b>
                <b>₹{member.total}</b>
              </div>
              {member.items.map((item, i) => (
                <p key={i}>
                  {item.quantity} × {item.name}
                </p>
              ))}
            </div>
          ))}
          <div className="flex justify-between font-bold">
            <span>Group total</span>₹{group.total}
          </div>
          <p>
            Host confirms checkout. Link expires at{" "}
            {new Date(group.expires * 1000).toLocaleTimeString([], {
              hour: "2-digit",
              minute: "2-digit",
            })}
            .
          </p>
        </>
      )}
      {guest && group?.participants && (
        <>
          {group.restaurant_id && (
            <button
              className="chip"
              disabled={blocked}
              onClick={() =>
                action(async () => {
                  if (menu) {
                    setMenu(null);
                    return;
                  }
                  const data = await (
                    await api("get_menu", {
                      restaurant_id: group.restaurant_id,
                    })
                  ).json();
                  setMenu(data.dishes.filter((d) => d.eligible));
                })
              }
            >
              {menu ? "Hide menu" : "Browse restaurant menu"}
            </button>
          )}
          {menu && (
            <div className="max-h-52 overflow-auto">
              {!menu.length && <p>No eligible dishes here.</p>}
              {menu.map((d) => (
                <button
                  key={d.id}
                  className="flex gap-2 items-center text-left py-2 w-full border-b border-black/10"
                  disabled={blocked}
                  onClick={() =>
                    action(async () =>
                      onCart(
                        await (
                          await api("add_to_cart", {
                            dish_id: d.id,
                            revision: cart.revision,
                          })
                        ).json(),
                      ),
                    )
                  }
                >
                  <span className="flex-1">
                    {d.name} · ₹{d.price}
                  </span>
                  <Plus size={16} />
                </button>
              ))}
            </div>
          )}
          <label className="block">
            Display name
            <input
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="Guest"
              maxLength={32}
            />
          </label>
          <p>Your name, dishes and subtotal will be visible to the group.</p>
          <button
            className="primary w-full"
            disabled={blocked || !cart.items.length}
            onClick={() => action(contribute)}
          >
            Move my cart to group · ₹{cart.total}
          </button>
        </>
      )}
      {invite && (
        <button onClick={exit} disabled={blocked} className="underline">
          Return to my cart
        </button>
      )}
      {!guest && (
        <>
          <button
            disabled={blocked}
            className="chip"
            onClick={() => action(share)}
          >
            <Copy size={15} />
            Copy group link
          </button>
          {link && (
            <>
              <input
                aria-label="Group link"
                readOnly
                value={link}
                onFocus={(e) => e.target.select()}
              />
              {["127.0.0.1", "localhost"].includes(location.hostname) && (
                <p>
                  Local demo link. Open it in another browser on this computer.
                </p>
              )}
            </>
          )}
          {group?.host && (
            <button
              disabled={blocked}
              className="block underline"
              onClick={() =>
                action(async () => {
                  await api("group/close", {});
                  setLink("");
                  setStatus("");
                })
              }
            >
              Close link and keep cart
            </button>
          )}
        </>
      )}
      {status && <p role="status">{status}</p>}
    </section>
  );
}
