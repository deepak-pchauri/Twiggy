// @vitest-environment jsdom
import React from "react";
import {createRoot} from "react-dom/client";
import {test, expect, vi} from "vitest";
import {Delivery} from "./Delivery";

test("opens Home, adds Work, then switches back to Home", async()=>{
  HTMLDialogElement.prototype.showModal = function(){this.open=true};
  HTMLDialogElement.prototype.close = function(){this.open=false};
  const home={id:"home",label:"Home",city:"Bengaluru",address:"Apt 5"};
  let saved=[home];
  const api=vi.fn(async(path,body)=>{
    if(path==="options") return Response.json({cities:["Bengaluru","Mumbai"]});
    if(path==="addresses"&&!body) return Response.json(saved);
    if(path==="addresses"){
      saved=[{...body,id:"work",address:body.street+", "+body.area},home];
    }else if(path==="addresses/home/select") saved.reverse();
    return Response.json({profile:saved[0],addresses:saved});
  });
  const change=vi.fn();
  const root=createRoot(document.body.appendChild(document.createElement("div")));
  root.render(<Delivery api={api} profile={home} cart={{items:[]}} onChange={change}/>);
  const get=s=>document.querySelector(s);
  const open=async()=>{
    await vi.waitFor(()=>expect(get("[aria-haspopup]")).toBeTruthy());
    get("[aria-haspopup]").click();
    await vi.waitFor(()=>expect(get("dialog[open] [aria-pressed=true]")).toBeTruthy());
  };
  await open();
  const add=[...document.querySelectorAll("button")].find(b=>b.textContent.includes("Add new address"));
  await vi.waitFor(()=>expect(add.disabled).toBe(false));
  add.click();
  await vi.waitFor(()=>expect(get("form")).toBeTruthy());
  get("[name=street]").value="Flat 302";
  get("[name=area]").value="Koramangala";
  get("form").requestSubmit();
  await vi.waitFor(()=>expect(get("[aria-haspopup]").textContent).toContain("Koramangala, Bengaluru"));
  expect(change.mock.calls[0][0].label).toBe("Work");
  await open();
  expect(get("[aria-pressed=true]").textContent).toContain("Work");
  get("[aria-pressed=false]").click();
  await vi.waitFor(()=>expect(change).toHaveBeenLastCalledWith(home));
  root.unmount();
});

test("a blocked address remains editable without switching delivery",async()=>{
  HTMLDialogElement.prototype.showModal = function(){this.open=true};
  const work={id:"work",label:"Work",city:"Mumbai",address:"12 Main, Bandra",area:"Bandra"};
  const home={id:"home",label:"Home",city:"Bengaluru",address:"mumbai",area:"",issue:"Needs correction"};
  const api=vi.fn(async(path,body)=>{
    if(path==="options")return Response.json({cities:["Mumbai","Bengaluru"]});
    if(path==="addresses")return Response.json([work,home]);
    return Response.json({profile:work,addresses:[work,{...body,id:"home",address:"14 Main, HSR"}]});
  });
  const change=vi.fn();
  const root=createRoot(document.body.appendChild(document.createElement("div")));
  root.render(<Delivery api={api} profile={work} cart={{items:[{}]}} onChange={change}/>);
  const get=s=>document.querySelector(s);
  await vi.waitFor(()=>expect(get("[aria-haspopup]")).toBeTruthy());
  get("[aria-haspopup]").click();
  await vi.waitFor(()=>expect(get('[aria-label="Edit Home address"]')?.disabled).toBe(false));
  get('[aria-label="Edit Home address"]').click();
  await vi.waitFor(()=>expect(get('[name=street]')?.value).toBe("mumbai"));
  expect(get('[name=city]').value).toBe("Bengaluru");
  get('[name=street]').value="14 Main";
  get('[name=area]').value="HSR";
  get("form").requestSubmit();
  await vi.waitFor(()=>expect(document.body.textContent).toContain("14 Main, HSR"));
  expect(api).toHaveBeenCalledWith("addresses/home",{street:"14 Main",area:"HSR",city:"Bengaluru",label:"Home"},"PUT");
  expect(change).not.toHaveBeenCalled();
  root.unmount();
});
