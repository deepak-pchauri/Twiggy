// @vitest-environment jsdom
import { test, expect, vi } from "vitest";

test("cart buttons change the right line, recalculate totals and remove the last portion", async () => {
  document.body.innerHTML = '<div id="root"></div>';
  vi.stubGlobal("localStorage", {twiggyToken: "test"});
  let revision = 1;
  const item = {id:"D01", name:"Paneer", price:184};
  const cart = quantity => ({revision, items:quantity ? [{...item,quantity}] : [],total:184*quantity});
  const edits = [];
  vi.stubGlobal("fetch", async (url, opts) => {
    if (url === "/api/addresses") return Response.json([]);
    if (url === "/api/profile") return Response.json({city:"Bengaluru",allergens:[]});
    if (url === "/api/events") return new Response("data: "+JSON.stringify({cart:cart(1)})+"\n\n");
    if (url !== "/api/add_to_cart") throw Error(url);
    const body = JSON.parse(opts.body);
    edits.push(body);
    revision++;
    return Response.json(cart(body.quantity || 0));
  });
  await import("./main.jsx");
  const click = async label => {
    const selector = '[aria-label^="'+label+'"]';
    await vi.waitFor(()=>expect(document.querySelector(selector)?.disabled).toBe(false));
    document.querySelector(selector).click();
  };
  await click("Increase");
  await vi.waitFor(()=>expect(document.querySelector("aside").textContent).toContain("₹368"));
  await click("Decrease");
  await vi.waitFor(()=>expect(document.querySelector("output").textContent).toBe("1"));
  await click("Remove");
  await vi.waitFor(()=>expect(document.body.textContent).toContain("Your cart is empty"));
  expect(edits).toEqual([
    {dish_id:"D01",revision:1,mode:"set",quantity:2},
    {dish_id:"D01",revision:2,mode:"set",quantity:1},
    {dish_id:"D01",revision:3,mode:"remove"},
  ]);
});
