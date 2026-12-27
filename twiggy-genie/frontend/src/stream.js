// Read both NDJSON and single-line SSE without async iteration on browser streams.
export async function read(res, onData) {
  const reader = res.body?.getReader?.();
  if (!reader) throw Error("Live updates need a browser with streaming support.");
  const decoder = new TextDecoder();
  let tail = "";
  function parse(line) {
    const text = line.trim();
    if (text && !text.startsWith(":"))
      onData(JSON.parse(text.replace(/^data:\s*/, "")));
  }
  try {
    while (true) {
      const {done, value} = await reader.read();
      if (done) {
        parse(tail + decoder.decode());
        return;
      }
      const lines = (tail + decoder.decode(value, {stream:true})).split("\n");
      tail = lines.pop();
      for (const line of lines) parse(line);
    }
  } catch (error) {
    await reader.cancel().catch(() => {});
    throw error;
  } finally {
    reader.releaseLock();
  }
}
