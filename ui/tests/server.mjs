// Local-only browser fixture. Exercise the built UI and real chunked HTTP responses.
import { createServer } from "node:http";
import { readFile } from "node:fs/promises";
import { resolve, extname, sep } from "node:path";
const root = resolve("dist");
const mime = {
  ".html": "text/html",
  ".js": "application/javascript",
  ".css": "text/css",
  ".woff2": "font/woff2",
  ".woff": "font/woff",
};
const python = 'def greet(name):\n    return f"Hello, {name} ☕"';
const json = ' {\n  "temperature_c": 18\n}\n';
createServer(async (req, res) => {
  function reply(status, body) {
    res.writeHead(status, { "content-type": "application/json" });
    res.end(JSON.stringify(body));
  }
  const path = new URL(req.url, "http://localhost").pathname;
  if (path.startsWith("/console/")) {
    const file = resolve(root, path.slice(9) || "index.html");
    if (!file.startsWith(root + sep)) {
      res.writeHead(404).end();
      return;
    }
    try {
      const buf = await readFile(file);
      res.writeHead(200, { "content-type": mime[extname(file)] });
      res.end(buf);
    } catch {
      res.writeHead(404).end();
    }
    return;
  }
  if (!["Bearer demo", "Bearer vision"].includes(req.headers.authorization)) {
    reply(401, { error: { message: "Invalid bearer key." } });
    return;
  }
  if (path === "/v1/models") {
    reply(200, { data: [{ id: "org/test" }] });
    return;
  }
  if (path.endsWith("/capabilities")) {
    const vision = req.headers.authorization === "Bearer vision";
    reply(200, {
      model: "org/test",
      inputs: vision ? ["text", "image"] : ["text"],
      max_model_len: 4096,
      images_per_request: vision ? 1 : 0,
    });
    return;
  }
  const bytes = [];
  for await (const b of req) bytes.push(b);
  const body = JSON.parse(Buffer.concat(bytes).toString());
  const prompt = body.messages.at(-1).content;
  if (path.endsWith("/token-count")) {
    if (prompt === "unavailable")
      reply(503, { error: { message: "Counter offline" } });
    else reply(200, { prompt_tokens: prompt === "oversize" ? 3950 : 42 });
    return;
  }
  if (prompt === "rate") {
    reply(429, { error: { message: "Client admission limit reached." } });
    return;
  }
  res.writeHead(200, { "content-type": "text/event-stream" });
  const frame = (text) =>
    "data: " +
    JSON.stringify({ choices: [{ delta: { content: text } }] }) +
    "\r\n\r\n";
  res.write(
    ': keepalive\r\n\r\ndata: {"choices":[{"delta":{"role":"assistant"}}]}\r\n\r\n',
  );
  if (prompt === "stop") {
    res.write(frame("Partial reply"));
    return;
  }
  if (prompt === "interrupt") {
    res.end(frame("Incomplete reply"));
    return;
  }
  const answer =
    prompt === "python"
      ? "\x60\x60\x60python\n" + python + "\n\x60\x60\x60"
      : prompt === "json"
        ? json
        : prompt === "unsafe"
          ? '<img src="https://invalid.example/a">'
          : JSON.stringify(body.messages);
  const usage =
    body.stream_options?.include_usage && prompt !== "missing usage"
      ? 'data: {"choices":[],"usage":{"prompt_tokens":42,"completion_tokens":17}}\r\n\r\n'
      : "";
  const first = Buffer.from(frame(answer.slice(0, -3)));
  const split = prompt === "python" ? first.indexOf(Buffer.from("☕")) + 1 : 10;
  res.write(first.subarray(0, split));
  setTimeout(() => res.write(first.subarray(split)), 10);
  setTimeout(
    () => res.end(frame(answer.slice(-3)) + usage + "data: [DONE]\r\n\r\n"),
    350,
  );
}).listen(18764, "127.0.0.1");
