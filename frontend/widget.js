/* Support chat widget. Add to any page:
   <script src="widget.js" data-api="" data-user="u1"></script>
   data-api: backend address ("" = same origin). data-user: fake login id. */
(function () {
  const tag = document.currentScript;
  const API = (tag && tag.dataset.api) || "";
  let user = (tag && tag.dataset.user) || "u1";
  const SUGGEST = ["What is your return policy?", "How long does shipping take?", "Where is my order A101?"];

  const css = `
  .sw{--ink:#14213d;--bg:#e9edf3;--surf:#fff;--line:#d5dce7;--mut:#5b6678;--acc:var(--sw-accent,#e8a200);--me:var(--sw-me,#14213d);--meink:#fff;--eb:#fdecea;--ei:#8a1c13;
    font:15px/1.5 "Segoe UI",system-ui,sans-serif;color:var(--ink)}
  @media(prefers-color-scheme:dark){.sw.sw-auto{--ink:#e8ecf5;--bg:#0d1220;--surf:#172036;--line:#2a3550;--mut:#98a3b8;--me:#e8a200;--meink:#14213d;--eb:#3a1a1a;--ei:#ffb4ab}}
  .sw *{box-sizing:border-box}
  .sw-fab{position:fixed;right:20px;bottom:20px;width:58px;height:58px;border-radius:50%;border:0;cursor:pointer;
    background:var(--acc);color:var(--sw-onacc,#14213d);display:grid;place-items:center;box-shadow:0 6px 20px rgba(0,0,0,.25);z-index:9998}
  .sw-fab:hover{transform:scale(1.05)}
  .sw-panel{position:fixed;right:20px;bottom:90px;width:380px;height:560px;max-height:calc(100vh - 110px);display:flex;flex-direction:column;
    background:var(--surf);border:1px solid var(--line);border-radius:16px;box-shadow:0 12px 40px rgba(0,0,0,.28);overflow:hidden;z-index:9999;
    transform-origin:bottom right;animation:swin .18s ease-out}
  .sw-panel[hidden]{display:none}
  @keyframes swin{from{opacity:0;transform:scale(.92)}}
  .sw-head{display:flex;justify-content:space-between;align-items:center;padding:12px 14px;background:var(--sw-head,var(--ink));color:#fff}
  @media(prefers-color-scheme:dark){.sw-auto .sw-head{background:#0d1220;border-bottom:1px solid var(--line)}}
  .sw-head b{display:block;font-size:15px}.sw-head small{opacity:.75;font-size:12px}
  .sw-ic{background:none;border:0;color:inherit;font-size:17px;cursor:pointer;padding:6px 8px;border-radius:8px}
  .sw-ic:hover{background:rgba(255,255,255,.15)}
  .sw-log{flex:1;overflow-y:auto;padding:14px;display:flex;flex-direction:column;gap:10px}
  .sw-m{display:flex}.sw-m.u{justify-content:flex-end}
  .sw-b{max-width:85%;padding:8px 12px;border-radius:14px;white-space:pre-wrap;overflow-wrap:anywhere;background:var(--bg)}
  .sw-m.u .sw-b{background:var(--me);color:var(--meink)}
  .sw-b.err{background:var(--eb);color:var(--ei)}
  .sw-b.live::after{content:"";display:inline-block;width:6px;height:1em;margin-left:3px;background:var(--acc);vertical-align:text-bottom;border-radius:2px;animation:swb 1s steps(2) infinite}
  .sw-b.typing{display:flex;gap:5px;padding:13px 14px}
  .sw-b.typing i{width:6px;height:6px;border-radius:50%;background:var(--mut);animation:swh 1s ease-in-out infinite}
  .sw-b.typing i:nth-child(2){animation-delay:.15s}.sw-b.typing i:nth-child(3){animation-delay:.3s}
  @keyframes swb{50%{opacity:0}}@keyframes swh{0%,60%,100%{transform:none}30%{transform:translateY(-4px)}}
  .sw-chips{display:flex;flex-wrap:wrap;gap:6px;padding:0 14px 10px}
  .sw-chips button{font:inherit;font-size:13px;color:var(--ink);background:var(--surf);border:1px solid var(--line);border-radius:999px;padding:5px 12px;cursor:pointer}
  .sw-chips button:hover{border-color:var(--acc)}
  .sw-form{display:flex;gap:8px;padding:10px 14px 14px;border-top:1px solid var(--line);align-items:flex-end}
  .sw-form textarea{flex:1;font:inherit;color:var(--ink);background:var(--bg);border:1px solid var(--line);border-radius:10px;padding:8px 12px;resize:none;max-height:100px}
  .sw-send{font:inherit;font-weight:600;border:0;border-radius:10px;padding:8px 14px;background:var(--acc);color:var(--sw-onacc,#14213d);cursor:pointer}
  .sw-send:disabled{opacity:.45;cursor:not-allowed}
  .sw :focus-visible{outline:2px solid var(--acc);outline-offset:2px}
  @media(max-width:480px){.sw-panel{inset:0;width:100%;height:100%;max-height:none;border-radius:0}}
  @media(prefers-reduced-motion:reduce){.sw *{animation:none!important}}`;
  document.head.append(Object.assign(document.createElement("style"), { textContent: css }));

  const root = document.createElement("div");
  root.className = "sw" + (tag && tag.dataset.theme === "auto" ? " sw-auto" : "");
  root.innerHTML = `
    <section class="sw-panel" hidden role="dialog" aria-label="Support chat">
      <div class="sw-head"><div><b>Support</b><small>Orders, returns, shipping</small></div>
        <div><button class="sw-ic" data-a="new" title="New chat" aria-label="New chat">&#8635;</button>
        <button class="sw-ic" data-a="close" title="Close" aria-label="Close chat">&#10005;</button></div></div>
      <div class="sw-log" aria-live="polite"></div><div class="sw-chips"></div>
      <form class="sw-form"><textarea rows="1" placeholder="Type your question" aria-label="Message"></textarea>
        <button class="sw-send" type="submit">Send</button></form>
    </section>
    <button class="sw-fab" aria-label="Open support chat" aria-expanded="false">
      <svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 12a8 8 0 0 1-11.6 7.1L4 20l1-4.6A8 8 0 1 1 21 12z"/></svg>
    </button>`;
  document.body.append(root);

  const $ = s => root.querySelector(s);
  const panel = $(".sw-panel"), fab = $(".sw-fab"), logEl = $(".sw-log"), chips = $(".sw-chips"),
        input = $("textarea"), send = $(".sw-send");
  let busy = false;
  const toBottom = () => { logEl.scrollTop = logEl.scrollHeight; };

  function bubble(who, text = "") {
    const row = document.createElement("div"); row.className = "sw-m " + who;
    const b = document.createElement("div"); b.className = "sw-b"; b.textContent = text;
    row.append(b); logEl.append(row); toBottom(); return b;
  }

  function welcome() {
    logEl.innerHTML = ""; chips.innerHTML = "";
    bubble("b", "Hi! I can check an order, explain returns or answer shipping questions.");
    SUGGEST.forEach(s => {
      const c = document.createElement("button"); c.type = "button"; c.textContent = s;
      c.onclick = () => ask(s); chips.append(c);
    });
  }

  function setOpen(open) {
    panel.hidden = !open; fab.setAttribute("aria-expanded", open);
    if (open) { if (!logEl.children.length) welcome(); input.focus(); } else fab.focus();
  }

  async function ask(text) {
    text = text.trim(); if (busy || !text) return;
    busy = true; send.disabled = true; chips.innerHTML = "";
    bubble("u", text); input.value = ""; input.style.height = "auto";
    const b = bubble("b"); b.className = "sw-b typing"; b.innerHTML = "<i></i><i></i><i></i>";
    let started = false, got = "";
    try {
      const r = await fetch(API + "/support", {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-User-Id": user },
        body: JSON.stringify({ message: text }),
      });
      if (!r.ok) throw new Error("The server returned " + r.status + ".");
      const rd = r.body.getReader(), dec = new TextDecoder(); let buf = "";
      for (;;) {
        const { done, value } = await rd.read(); if (done) break;
        buf += dec.decode(value, { stream: true });
        let i;
        while ((i = buf.indexOf("\n\n")) >= 0) {         // an SSE event ends with a blank line
          const line = buf.slice(0, i).trim(); buf = buf.slice(i + 2);
          if (!line.startsWith("data:")) continue;
          const p = line.slice(5).trim(); if (p === "[DONE]") continue;
          const d = JSON.parse(p); if (d.error) throw new Error(d.error);
          if (!started) { started = true; b.className = "sw-b live"; b.textContent = ""; }
          got += d.text; b.textContent = got; toBottom();
        }
      }
      b.className = "sw-b"; if (!got) b.textContent = "No reply came back. Please try again.";
    } catch (e) {
      b.className = "sw-b err";
      b.textContent = (got ? got + "\n\n" : "") + (e instanceof TypeError
        ? "Cannot reach the support server. Check that it is running." : e.message);
    }
    busy = false; send.disabled = false; input.focus();
  }

  async function reset() {
    try { await fetch(API + "/support/history", { method: "DELETE", headers: { "X-User-Id": user } }); } catch {}
    welcome();
  }

  fab.onclick = () => setOpen(panel.hidden);
  root.addEventListener("click", e => {
    const a = e.target.closest("[data-a]"); if (!a) return;
    a.dataset.a === "close" ? setOpen(false) : reset();
  });
  document.addEventListener("keydown", e => { if (e.key === "Escape" && !panel.hidden) setOpen(false); });
  $(".sw-form").onsubmit = e => { e.preventDefault(); ask(input.value); };
  input.addEventListener("input", () => { input.style.height = "auto"; input.style.height = Math.min(input.scrollHeight, 100) + "px"; });
  input.addEventListener("keydown", e => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); ask(input.value); } });

  // The host site calls this when the logged-in user changes
  window.SupportWidget = {
    setUser(id) { user = id; if (!panel.hidden || logEl.children.length) welcome(); },
    open(text) { if (panel.hidden) setOpen(true); if (text) ask(text); },
  };
})();
