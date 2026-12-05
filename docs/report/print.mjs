import fs from "node:fs";

const [, , wsUrl, outPath] = process.argv;
if (!wsUrl || !outPath) {
  console.error("usage: node print.mjs <ws-url> <out.pdf>");
  process.exit(2);
}

const ws = new WebSocket(wsUrl);
let nextId = 1;
const pending = new Map();
const events = [];

function send(method, params = {}) {
  const id = nextId++;
  ws.send(JSON.stringify({ id, method, params }));
  return new Promise((resolve, reject) => pending.set(id, { resolve, reject }));
}

ws.addEventListener("message", (event) => {
  const message = JSON.parse(event.data);
  if (message.id && pending.has(message.id)) {
    const { resolve, reject } = pending.get(message.id);
    pending.delete(message.id);
    if (message.error) reject(new Error(message.error.message));
    else resolve(message.result);
  } else if (message.method) {
    events.push(message.method);
  }
});

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

ws.addEventListener("open", async () => {
  try {
    await send("Page.enable");
    await send("Runtime.enable");

    for (let i = 0; i < 120; i += 1) {
      const ready = await send("Runtime.evaluate", {
        expression: "document.readyState",
        returnByValue: true,
      });
      if (ready.result.value === "complete") break;
      await sleep(250);
    }

    await send("Emulation.setEmulatedMedia", {
      media: "print",
      features: [{ name: "prefers-color-scheme", value: "light" }],
    });
    await send("Runtime.evaluate", {
      expression: "document.fonts.ready.then(() => true)",
      awaitPromise: true,
      returnByValue: true,
    });
    await sleep(1200);

    const footer = `
      <div style="width:100%;margin:0 1.5cm;display:flex;justify-content:space-between;
        font-family:'Segoe UI',Arial,sans-serif;font-size:8px;color:#94a3b8;">
        <span>OracleDock Studio &middot; Technical Report</span>
        <span>Page <span class="pageNumber"></span> of <span class="totalPages"></span></span>
      </div>`;
    const header = `<div style="font-size:0;"></div>`;

    const result = await send("Page.printToPDF", {
      printBackground: true,
      displayHeaderFooter: true,
      headerTemplate: header,
      footerTemplate: footer,
      marginTop: 0.55,
      marginBottom: 0.65,
      marginLeft: 0,
      marginRight: 0,
      paperWidth: 8.27,
      paperHeight: 11.69,
      preferCSSPageSize: true,
      scale: 1,
    });

    fs.writeFileSync(outPath, Buffer.from(result.data, "base64"));
    console.log(`printed ${outPath}`);
    ws.close();
    process.exit(0);
  } catch (error) {
    console.error(error.stack || String(error));
    process.exit(1);
  }
});

ws.addEventListener("error", (event) => {
  console.error("websocket error", event.message || "");
  process.exit(1);
});
