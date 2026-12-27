// @vitest-environment jsdom
import React from "react";
import { createRoot } from "react-dom/client";
import { test, expect, vi } from "vitest";

test("chat keeps ten receipts, repeats the selected one and resets without erasing receipts", async () => {
  document.body.innerHTML = '<div id="root"></div>';
  vi.stubGlobal("localStorage", { twiggyToken: "test" });
  const orders = Array.from({ length: 11 }, (_, i) => ({
    order_id: "id" + i,
    created_at: Date.now(),
    total: 100 + i,
    status: "DELIVERED",
    items: [{ restaurant: "Cafe " + i, name: "Dosa", quantity: 2 }],
  }));
  const requests = [];
  vi.stubGlobal("fetch", async (url, opts) => {
    const body = opts.body && JSON.parse(opts.body);
    requests.push([url, body]);
    if (url === "/api/profile")
      return Response.json({ city: "Bengaluru", allergens: [] });
    if (url === "/api/addresses") return Response.json([]);
    if (url === "/api/recommendations") return Response.json({ choices: [] });
    if (url === "/api/events")
      return new Response(
        "data: " +
          JSON.stringify({
            cart: { items: [], total: 0, revision: 5 },
            order: orders[0],
          }) +
          "\n\n",
      );
    if (url === "/api/track_order")
      return Response.json({ ...orders[0], previous: orders.slice(1) });
    if (url === "/api/chat")
      return new Response(
        JSON.stringify({ word: "Review your cart. Reply “yes”" }) + "\n",
      );
    if (url === "/api/chat/new") return Response.json({ reset: true });
    throw Error(url);
  });
  await import("./main.jsx");
  const button = (text) =>
    [...document.querySelectorAll("button")].find((b) =>
      b.textContent.includes(text),
    );
  await vi.waitFor(() =>
    expect(button("Recent orders")?.textContent).toContain("10"),
  );
  button("Recent orders").click();
  await vi.waitFor(() =>
    expect(document.querySelectorAll("article")).toHaveLength(10),
  );
  document.querySelectorAll("article button")[3].click();
  await vi.waitFor(() => expect(button("Yes, confirm")).toBeTruthy());
  expect(requests.find(([url]) => url === "/api/chat")[1].repeat).toEqual({
    order_id: "id3",
    revision: 5,
    allow_replace: false,
  });
  button("New chat").click();
  await vi.waitFor(() => expect(button("Yes, confirm")).toBeFalsy());
  expect(requests.some(([url]) => url === "/api/chat/new")).toBe(true);
  expect(button("Recent orders").textContent).toContain("10");
});
