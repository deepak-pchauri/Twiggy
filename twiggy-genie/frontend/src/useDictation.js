import {useEffect, useRef, useState} from "react";

const errors = {
  "not-allowed":"Allow microphone access for this site in browser settings, then try again.",
  "service-not-allowed":"Speech recognition is blocked. Check browser permissions or use keyboard dictation.",
  "audio-capture":"Check your microphone and the browser’s microphone permission in system settings.",
  "no-speech":"No speech detected. Tap the mic and speak after “Listening” appears.",
  network:"Speech recognition could not connect. Check your connection or use keyboard dictation.",
  "language-not-supported":"Indian English dictation is unavailable. Try keyboard dictation.",
};

export function useDictation(input, setInput) {
  const current = useRef(null);
  const [active, setActive] = useState(false);
  const [status, setStatus] = useState("");
  function cancel() {
    const session = current.current;
    if (!session) return;
    current.current = null;
    clearTimeout(session.timer);
    session.mic.abort();
  }
  useEffect(() => () => cancel(), []);

  function toggle() {
    const Speech = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!Speech) {
      setStatus("Voice recognition is unavailable in this browser. Use keyboard dictation or try Chrome.");
      return;
    }
    if (current.current) {
      const session = current.current;
      if (session.stopping) return;
      session.stopping = true;
      setStatus("Finishing dictation…");
      clearTimeout(session.timer);
      session.timer = setTimeout(() => session.finish(), 3000);
      try { session.mic.stop(); } catch { session.finish(); }
      return;
    }
    try {
      window.speechSynthesis?.cancel();
      const mic = new Speech();
      const session = {mic};
      current.current = session;
      let heard = false;
      session.finish = (message) => {
        if (current.current !== session) return;
        current.current = null;
        clearTimeout(session.timer);
        setActive(false);
        setStatus(message || (heard ? "Review your message before sending." : errors["no-speech"]));
      };
      mic.lang = "en-IN";
      mic.interimResults = true;
      mic.continuous = false;
      mic.onstart = () => {
        if (current.current !== session || session.stopping) return;
        clearTimeout(session.timer);
        setStatus("Listening… Tap the mic to stop.");
      };
      mic.onresult = (event) => {
        if (current.current !== session) return;
        const transcript = Array.from(event.results, r => r[0].transcript.trim()).join(" ").trim();
        if (transcript) {
          heard = true;
          setInput([input.trimEnd(),transcript].filter(Boolean).join(" ").slice(0,500));
        }
      };
      mic.onerror = e => session.finish(errors[e.error] || "Dictation stopped. Tap the mic to retry.");
      mic.onend = () => session.finish();
      setActive(true);
      setStatus("Starting microphone…");
      session.timer = setTimeout(() => {
        session.finish("Microphone did not start. Check browser permissions and try again.");
        mic.abort();
      }, 15000);
      mic.start();
    } catch (err) {
      clearTimeout(current.current?.timer);
      current.current = null;
      setActive(false);
      setStatus(err.name === "NotAllowedError" ? errors["not-allowed"] : "Could not start dictation. Check microphone access and retry.");
    }
  }
  return {active, status, toggle, clear:()=>setStatus("")};
}
