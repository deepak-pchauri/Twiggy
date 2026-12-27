// @vitest-environment jsdom
import React from "react";
import { createRoot } from "react-dom/client";
import { test, expect, vi } from "vitest";
import { Group } from "./Group";
import { Picks } from "./Picks";

test("friends can contribute and continue watching group changes", async () => {
  const node = document.createElement("div");
  document.body.append(node);
  const root = createRoot(node);
  const group = {
    participants: [{ name: "Host", items: [], total: 0 }],
    city: "Mumbai",
    total: 0,
    expires: 2000000000,
  };
  const cart = { items: [{}], total: 184, revision: 3 };
  const api = vi.fn(async () =>
    Response.json({ items: [], revision: 4, total: 0 }),
  );
  const update = vi.fn();
  const render = () =>
    root.render(
      <Group
        api={api}
        group={group}
        invite="test"
        cart={cart}
        onCart={update}
      />,
    );
  render();
  await vi.waitFor(() => expect(node.textContent).toContain("Move my cart"));
  node.querySelector("button.primary").click();
  await vi.waitFor(() => expect(update).toHaveBeenCalled());
  expect(api).toHaveBeenCalledWith("group/contribute", {
    invite: "test",
    name: "Guest",
    revision: 3,
  });
  group.total = 184;
  group.participants.push({
    name: "Guest",
    mine: true,
    total: 184,
    items: [{ name: "Biryani", quantity: 1 }],
  });
  render();
  await vi.waitFor(() => expect(node.textContent).toContain("Guest (you)"));
  expect(node.textContent).toContain("Biryani");
  root.unmount();
});

test("weather and history picks add the exact suggested dish", async () => {
  const node = document.createElement("div");
  const root = createRoot(node);
  const dish = {
    id: "D1685",
    name: "Veg Dum Biryani",
    restaurant: "Masala Cafe",
    eta_minutes: 29,
    price: 184,
    reasons: ["Ordered before", "Rainy-day pick"],
  };
  const api = async () =>
    Response.json({
      choices: [dish],
      weather: { condition: "Rain", temp: 25 },
      city: "Mumbai",
      revision: 2,
      meal: "Lunch",
    });
  const add = vi.fn();
  root.render(<Picks api={api} add={add} city="Mumbai" revision={2} />);
  await vi.waitFor(() => expect(node.textContent).toContain("Rainy-day pick"));
  expect(node.textContent).toContain("Ordered before");
  node.querySelector("button").click();
  expect(add).toHaveBeenCalledWith(dish);
  root.unmount();
});
