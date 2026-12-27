// @vitest-environment jsdom
import {test, expect, vi} from "vitest";

test("a streamed reply stays visible when scrolling returns a promise", async () => {
  document.body.innerHTML = '<div id="root"></div>';
  vi.stubGlobal("localStorage", {twiggyToken:"test"});
  Element.prototype.scrollIntoView = vi.fn(async () => {});
  const text = "order somthing spicy under 30 min";
  vi.stubGlobal("fetch", async (url, options) => {
    if (url === "/api/addresses") return Response.json([]);
    if (url === "/api/profile") return Response.json({city:"Bengaluru", allergens:[], budget:500});
    if (url === "/api/events") return new Response(new ReadableStream({}));
    expect(JSON.parse(options.body).message).toBe(text);
    return new Response([{tool:"search_restaurants",result:1},{word:"Review your cart. "},{word:"Reply “yes”"}].map(x=>JSON.stringify(x)+"\n").join(""));
  });
  await import("./main.jsx");
  await vi.waitFor(()=>expect(document.body.textContent).toContain("Bengaluru"));
  const input = document.querySelector("input");
  Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,"value").set.call(input,text);
  input.dispatchEvent(new Event("input",{bubbles:true}));
  await new Promise(r=>setTimeout(r,10));
  input.form.dispatchEvent(new Event("submit",{bubbles:true,cancelable:true}));
  await vi.waitFor(()=>expect(document.body.textContent).toContain("Yes, confirm"));
  expect(document.body.textContent).toContain(text);
  expect(document.body.textContent).toContain("Review your cart.");
});
