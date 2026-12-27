// @vitest-environment jsdom
import {test,expect,vi} from "vitest";
import {read} from "./stream";

test("chat and live cart data work without pipeThrough or async iteration",async()=>{
 const bytes=new TextEncoder().encode('{"word":"₹272"}\n: heartbeat\r\ndata: {"cart":{"total":272}}\r\n\r\n{"word":"done"}');
 let n=0;
 const reader={read:async()=> n<bytes.length?{value:bytes.slice(n,++n),done:false}:{done:true},releaseLock:vi.fn()};
 const events=[];
 await read({body:{getReader:()=>reader}},e=>events.push(e));
 expect(events).toEqual([{word:"₹272"},{cart:{total:272}},{word:"done"}]);
 expect(reader.releaseLock).toHaveBeenCalled();
});

test("dictation shows permission errors, retries and lets the user review before sending",async()=>{
 document.body.innerHTML='<div id="root"></div>';
 vi.stubGlobal("localStorage",{twiggyToken:"demo"});
 let mic;
 window.webkitSpeechRecognition=class {
  start(){mic=this; this.onstart()}
  stop(){this.onend()}
 };
 const request=vi.fn(async url=>url==="/api/addresses"?Response.json([]):url==="/api/profile"?Response.json({city:"Bengaluru",allergens:[]}):new Response(new ReadableStream({})));
 vi.stubGlobal("fetch",request);
 await import("./main.jsx");
 await vi.waitFor(()=>expect(document.body.textContent).toContain("Bengaluru"));
 const button=document.querySelector('[title="Dictate"]');
 button.click();
 mic.onerror({error:"not-allowed"});
 mic.onend();
 await vi.waitFor(()=>expect(document.body.textContent).toContain("Allow microphone access"));
 button.click();
 await vi.waitFor(()=>expect(document.body.textContent).toContain("Listening"));
 mic.onresult({results:[[{transcript:"Light"}]]});
 mic.onresult({results:[[{transcript:"Light breakfast"}]]});
 await vi.waitFor(()=>expect(document.querySelector("input").value).toBe("Light breakfast"));
 button.click();
 await vi.waitFor(()=>expect(document.querySelector("input").readOnly).toBe(false));
 expect(request.mock.calls.map(x=>x[0])).not.toContain("/api/chat");
});
