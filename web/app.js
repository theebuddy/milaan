// Milaan's screen. No libraries. Everything that came from an invoice is escaped by h`` before it reaches the page.
const main = document.querySelector("#main"), say = document.querySelector("#say");

class Safe { constructor(s) { this.s = s; } toString() { return this.s; } }
const esc = v => v instanceof Safe ? v.s : Array.isArray(v) ? v.map(esc).join("") : v === null || v === undefined || v === false ? "" :
  String(v).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
const h = (parts, ...values) => new Safe(parts.reduce((out, p, i) => out + esc(values[i - 1]) + p));

const rupees = v => v === null || v === "" || isNaN(+String(v).replace(/,/g, "")) ? "" :
  "₹" + (+String(v).replace(/,/g, "")).toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const day = iso => new Date(iso + "T00:00").toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" });
const when = iso => new Date(iso).toLocaleString("en-IN", { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" });

async function call(path, body) {
  let answer;
  try {
    answer = await fetch("/api" + path, body === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  } catch { throw new Error("Milaan isn't running. Start it again, then reload this page."); }
  if (answer.ok) return answer.json();
  const problem = await answer.json().catch(() => ({}));
  throw new Error(typeof problem.detail === "string" ? problem.detail : "Some of the values can't be used. Check the date and the figures.");
}

const wide = () => matchMedia("(min-width: 1181px)").matches;
const DECIDED = { approved: "Approved for payment", held: "On hold", returned: "Marked as sent back" };
const GROUPS = [["hold", "Don't pay yet", i => i.status === "waiting" && i.step === "hold"],
                ["ask", "Something to sort out", i => i.status === "waiting" && ["ask_supplier", "fix_our_records"].includes(i.step)],
                ["ok", "Everything matches", i => i.status === "waiting" && i.step === "approve"],
                ["done", "Decided", i => i.status !== "waiting"]];

/* ---------- desk ---------- */
let list = null, timer = 0;

function queue(current) {
  const reading = list.ready + list.broken < list.total;
  return h`<h1 class="sr">Invoices</h1>
    ${reading && h`<div class="loading"><label>Reading invoices, ${list.ready} of ${list.total}<progress max="${list.total}" value="${list.ready}"></progress></label></div>`}
    ${GROUPS.map(([name, title, test]) => {
      const items = list.invoices.filter(test);
      return items.length > 0 && h`<h2>${title}<span>${items.length}</span></h2><ul class="${name}">${items.map(i => h`<li><a href="#/invoice/${i.id}" ${i.id === current && new Safe('aria-current="true"')}>
        <span class="slip"></span><strong>${i.supplier}</strong><span class="amount">${rupees(i.total)}</span><small>${i.status === "waiting" ? i.main : DECIDED[i.status]}</small></a></li>`)}</ul>`;
    })}`;
}

async function drawQueue(current) {
  list = await call("/invoices");
  const place = document.querySelector(".queue");
  if (!place) return;
  const kept = place.scrollTop, focused = document.activeElement?.closest?.(".queue a")?.getAttribute("href");
  place.innerHTML = queue(current);
  place.scrollTop = kept;
  if (focused) place.querySelector(`a[href="${focused}"]`)?.focus();
  clearTimeout(timer);
  if (list.ready + list.broken < list.total) timer = setTimeout(() => drawQueue(openId()).catch(() => {}), 1200);
}
const openId = () => location.hash.match(/^#\/invoice\/(\d{3})$/)?.[1];

async function desk(id) {
  if (!document.querySelector(".desk")) main.innerHTML = h`<div class="desk"><nav class="queue" aria-label="Invoices"></nav><div class="case"></div></div>`;
  document.querySelector(".desk").classList.toggle("open", !!id);
  await drawQueue(id);
  if (!id && wide()) {
    const first = GROUPS.flatMap(([, , test]) => list.invoices.filter(test))[0];
    if (first) return location.replace("#/invoice/" + first.id);
    document.querySelector(".case").innerHTML = h`<p class="quiet">Reading the first invoices…</p>`;
    return void setTimeout(() => location.hash.replace("#/", "") === "" && desk(), 900);
  }
  if (!id) return;
  document.querySelector(`.queue a[aria-current]`)?.scrollIntoView({ block: "nearest" });
  const item = await call("/invoices/" + id);
  if (openId() === id) drawCase(item, true);
}

const circle = ([a, b, c, d]) => {
  const x = (a + c) / 2, y = (b + d) / 2, w = (c - a) / 2 + 1.1, t = (d - b) / 2 + .75;
  return `M${x - w * .3} ${y - t * 1.02}C${x + w * .75} ${y - t * 1.25} ${x + w * 1.12} ${y - t * .5} ${x + w} ${y + t * .15}C${x + w * .85} ${y + t * 1.2} ${x - w * .7} ${y + t * 1.25} ${x - w} ${y + t * .2}C${x - w * 1.15} ${y - t * .75} ${x - w * .5} ${y - t * 1.15} ${x + w * .25} ${y - t * 1.12}`;
};
const tick = m => `M${m.box[2] + (m.tight ? -.6 : .75)} ${(m.box[1] + m.box[3]) / 2 + (m.tight ? -1.7 : .1)}l.55 .75 1.05 -1.75`;
const dot = m => m.tight ? m.box[0] - 2.6 : m.box[2] + 2.6;

function pencil(marks) {
  return marks.map(m => m.kind === "ok" ? h`<g class="ok"><path class="pencil" pathLength="1" d="${tick(m)}"/></g>` :
    h`<g class="mark ${m.kind}" data-finding="${m.finding}"><path class="wash" d="${circle(m.box)}Z"/><path class="pencil" pathLength="1" d="${circle(m.box)}"/>
      <circle class="dot" cx="${dot(m)}" cy="${(m.box[1] + m.box[3]) / 2}" r="1.35"/><text x="${dot(m)}" y="${(m.box[1] + m.box[3]) / 2 + .66}">${m.finding}</text></g>`);
}

function verdict(item) {
  const codes = item.findings.map(f => f.code), a = item.advice, s = item.seller;
  const phone = s && `Call ${s.name} on ${s.phone}, the number already in our books. Don't use a number from this email.`;
  let title, text;
  if (item.status !== "waiting") return h`<div class="verdict ${item.status === "held" ? "hold" : item.status === "returned" ? "ask" : ""}"><h2>${DECIDED[item.status]}</h2><p>${item.reason || "No note was written."}</p></div>`;
  if (a.next_step === "hold") {
    title = "Don't pay yet";
    text = codes.includes("duplicate") ? "Compare it with the earlier invoice before anything else." : codes.includes("unknown_supplier") ? "Find out who ordered this. Nobody here has approved this supplier." : phone || "Check with the supplier in person.";
  } else if (a.next_step === "approve") { title = "Ready to approve"; text = "The invoice agrees with the order and the delivery."; }
  else if (codes.includes("unread")) { title = item.scan ? "Type in this scan" : "Fill in what's missing"; text = "Read the page and enter the values below. Every check then runs again."; }
  else if (a.next_step === "fix_our_records") { title = "Our records need fixing"; text = "The supplier looks right and our books are behind."; }
  else { title = "Something doesn't match"; text = item.notes.length ? "Read our staff's note below first. It may explain this. If not, ask the supplier." : "Ask the supplier to explain or correct it."; }
  return h`<div class="verdict ${a.next_step === "hold" ? "hold" : a.next_step === "approve" ? "" : "ask"}"><h2>${title}</h2><p>${a.by === "AI" ? a.reason : text}</p>
    ${a.by === "AI" && h`<p class="quiet">Suggested by AI after looking up ${a.looked_at.length || "no"} record${a.looked_at.length === 1 ? "" : "s"}. You decide.</p>`}</div>`;
}

const FIELDS = [["supplier_name", "Supplier"], ["supplier_gstin", "Supplier GST number"], ["invoice_number", "Invoice number"], ["invoice_date", "Invoice date"], ["po_number", "Order number"], ["buyer_gstin", "Our GST number on it"],
  ["taxable_value", "Value before tax"], ["cgst", "CGST"], ["sgst", "SGST"], ["igst", "IGST"], ["total", "Total"], ["bank_account", "Bank account"], ["ifsc", "IFSC"]];
const COLUMNS = [["description", "Item"], ["hsn", "HSN code"], ["quantity", "Quantity"], ["rate", "Rate"], ["amount", "Amount"]];
const lineRow = (l = {}, n = 1) => h`<div class="line">${COLUMNS.map(([k, label]) => h`<input type="text" data-k="${k}" aria-label="${label}, line ${n}" placeholder="${label}" value="${l[k]}" maxlength="80">`)}</div>`;

function readingForm(item) {
  const open = item.status === "waiting" && item.findings.some(f => f.code === "unread");
  if (item.status === "approved") return "";
  return h`<details class="typed" ${open && new Safe("open")}><summary>${open ? "Type in the values" : "Fix a value that was read wrongly"}</summary>
    <form novalidate><p class="wide quiet">Copy what is printed, even if it looks wrong. Leave a box empty if it isn't on the page.</p>
      ${FIELDS.map(([k, label]) => h`<label>${label}<input type="${k === "invoice_date" ? "date" : "text"}" name="${k}" value="${item.reading[k]}" maxlength="80" autocomplete="off"></label>`)}
      <fieldset class="lines wide"><legend>Items</legend><div class="line head" aria-hidden="true">${COLUMNS.map(([, l]) => h`<span>${l}</span>`)}</div>
        ${(item.reading.lines.length ? item.reading.lines : [{}]).map((l, i) => lineRow(l, i + 1))}</fieldset>
      <p class="wide buttons"><button type="button" class="more">Add an item</button><button class="main">Save and check again</button></p><p class="wide error" role="alert"></p></form></details>`;
}

function decision(item) {
  if (item.status === "approved") return h`<p><a href="#/pay">See it in the payment list</a></p>`;
  if (item.status !== "waiting") return h`<form class="decide"><button name="to" value="waiting">Move back to waiting</button><p class="error" role="alert"></p></form>`;
  const stop = item.findings.some(f => f.level === "stop"), ask = item.findings.some(f => f.level === "ask"), blocked = item.findings.some(f => ["unread", "unknown_supplier"].includes(f.code));
  return h`<form class="decide" novalidate><h2>Your decision</h2>
    <label>Note ${ask || stop ? "(needed if you approve)" : "(optional)"}<textarea name="reason" rows="2" maxlength="500"></textarea></label>
    ${stop && !blocked && h`<label class="check"><input type="checkbox" name="checked"><span>I checked this with the supplier, using contact details we already had</span></label>`}
    <p class="buttons">${!blocked && h`<button name="to" value="approved" class="${!stop && !ask ? "main" : ""}">Approve for payment</button>`}
      <button name="to" value="held" class="${stop ? "main" : ""}">Put on hold</button><button name="to" value="returned">Mark as sent back</button></p>
    ${blocked && h`<p class="quiet">Approval opens once the supplier and every figure are known.</p>`}
    <p class="error" role="alert"></p></form>`;
}

function drawCase(item, fresh) {
  const place = document.querySelector(".case"), a = item.advice;
  document.title = `${item.supplier}, invoice ${item.number || item.id} | Milaan`;
  const next = GROUPS.slice(0, 3).flatMap(([, , t]) => list.invoices.filter(t)).find(i => i.id !== item.id);
  const toType = item.status === "waiting" && item.findings.some(f => f.code === "unread");
  place.innerHTML = h`<a class="back" href="#/">All invoices</a>
    <div><div class="paper ${fresh && "fresh"}"><img src="/api/invoices/${item.id}/page.png" width="1190" height="1684" alt="The invoice from ${item.supplier}"><svg viewBox="0 0 100 141.5" aria-hidden="true">${pencil(item.marks)}</svg></div>
      <p class="legend">${item.scan ? "This is a photo or scan, so there is no text to mark. Compare it by eye." : "A tick means the figure agrees with our records. A numbered circle is explained in the list."}</p></div>
    <div class="side"><div><h1>${item.supplier}</h1><p class="about">${item.number ? h`Invoice ${item.number}${item.total && h` for ${rupees(item.total)}`}. ` : ""}Came from ${item.sender} on ${day(item.received)}.</p></div>
      ${verdict(item)}
      ${item.findings.length > 0 && h`<ol class="findings">${item.findings.map((f, i) => h`<li class="${f.level}" data-finding="${i + 1}"><span class="n">${i + 1}</span><div><h2>${f.title}</h2><p>${f.detail}</p></div></li>`)}</ol>`}
      ${item.notes.length > 0 && item.findings.length > 0 && h`<div class="known"><h2>Our staff wrote</h2><ul>${item.notes.map(n => h`<li>${n.text} <span class="quiet">${n.written_by}, ${day(n.date)}</span></li>`)}</ul></div>`}
      ${a.email_draft && item.status === "waiting" && h`<div><h2>Email you could send</h2><p style="white-space:pre-wrap">${a.email_draft}</p></div>`}
      ${toType && readingForm(item)}
      ${decision(item)}
      ${item.status !== "waiting" && next && h`<p><a class="button main" href="#/invoice/${next.id}">Next invoice</a></p>`}
      ${!toType && readingForm(item)}
      ${item.due && h`<details><summary>When to pay: by ${day(item.due.day)}</summary><p>${item.due.why[0].toUpperCase() + item.due.why.slice(1)}. In India, micro and small suppliers must be paid within 45 days with a written agreement, or 15 days without one.</p></details>`}
      ${item.order.length > 0 && h`<details><summary>What we ordered and received</summary><div class="scroll" tabindex="0" role="region" aria-label="Order ${item.reading.po_number}"><table><tr><th>Item</th><th class="num">Ordered</th><th class="num">Arrived</th><th class="num">Agreed rate</th></tr>
        ${item.order.map(l => h`<tr><td>${l.description}</td><td class="num">${l.quantity}</td><td class="num">${l.received}</td><td class="num">${rupees(l.rate)}</td></tr>`)}</table></div></details>`}
      ${list.ai && item.status === "waiting" && h`<details class="ai"><summary>Ask the AI to read this one</summary><p>Sends this invoice's picture to Claude. It costs a small amount each time.${item.cost > 0 && ` Spent on this one so far: $${item.cost.toFixed(4)}.`}</p><p class="buttons"><button type="button">Read with AI</button></p><p class="error" role="alert"></p></details>`}
      <details class="history"><summary>What happened to this invoice</summary><ul>${item.history.map(l => h`<li><time>${when(l.at)}</time> ${l.who}: ${l.what}</li>`)}</ul></details></div>`;
  if (fresh) place.scrollTop = 0;
  wire(place, item);
}

function wire(place, item) {
  const light = (n, on) => place.querySelectorAll(`[data-finding="${n}"]`).forEach(e => e.classList.toggle("lit", on));
  place.querySelectorAll("[data-finding]").forEach(e => {
    e.addEventListener("mouseenter", () => light(e.dataset.finding, true));
    e.addEventListener("mouseleave", () => light(e.dataset.finding, false));
  });
  const send = async (form, path, body, done) => {
    const error = form.querySelector(".error"), buttons = [...form.querySelectorAll("button")];
    error.textContent = "";
    buttons.forEach(b => b.disabled = true);
    try {
      const fresh = await call(path, body);
      await drawQueue(item.id);
      drawCase(fresh, true);
      document.querySelector(".verdict").scrollIntoView({ block: "nearest" });
      say.textContent = done(fresh);
      main.focus({ preventScroll: true });
    } catch (problem) { error.textContent = problem.message; buttons.forEach(b => b.disabled = false); }
  };
  place.querySelector(".decide")?.addEventListener("submit", e => {
    e.preventDefault();
    const form = e.target, to = e.submitter?.value ?? "held";
    send(form, `/invoices/${item.id}/decision`, { decision: to, reason: form.reason?.value ?? "", checked_outside: form.checked?.checked ?? false }, i => DECIDED[i.status] ?? "Moved back to waiting");
  });
  const typed = place.querySelector(".typed form");
  typed?.querySelector(".more").addEventListener("click", () => {
    const rows = typed.querySelectorAll(".line:not(.head)");
    rows[rows.length - 1].insertAdjacentHTML("afterend", String(lineRow({}, rows.length + 1)));
    typed.querySelector(".line:last-child input").focus();
  });
  typed?.addEventListener("submit", e => {
    e.preventDefault();
    const body = Object.fromEntries(FIELDS.map(([k]) => [k, typed.elements[k].value]));
    body.invoice_date ||= null;
    body.lines = [...typed.querySelectorAll(".line:not(.head)")].map(r => Object.fromEntries([...r.children].map(i => [i.dataset.k, i.value])));
    send(typed, `/invoices/${item.id}/reading`, body, i => `Saved. ${i.findings.length} findings.`);
  });
  const robot = place.querySelector(".ai");
  robot?.querySelector("button").addEventListener("click", e => { e.target.textContent = "Reading…"; send(robot, `/invoices/${item.id}/ai`, {}, () => "Read by AI").finally(() => e.target.textContent = "Read with AI"); });
}

/* ---------- other pages ---------- */
async function pay() {
  const { rows, total } = await call("/to-pay");
  main.innerHTML = h`<div class="sheet"><h1>To pay</h1>
    ${rows.length === 0 ? h`<div class="empty"><p>No invoice is approved yet. Approve one and it appears here with the date to pay it by.</p><p><a href="#/">Open the invoices</a></p></div>` :
    h`<p>${rows.length} approved, ${rupees(total)} in all. Account numbers come from our own records, never from the invoice.</p>
      <p><a class="button main" href="/api/to-pay.xlsx" download>Download as Excel</a></p>
      <div class="scroll" tabindex="0" role="region" aria-label="Approved invoices"><table><tr><th>Pay by</th><th>Supplier</th><th>Invoice</th><th class="num">Amount</th><th>Account and IFSC</th><th>Why this date</th></tr>
      ${rows.map(r => h`<tr><td>${day(r.pay_by)}</td><td>${r.supplier}</td><td><a href="#/invoice/${r.id}">${r.invoice}</a></td><td class="num">${rupees(r.amount)}</td><td>${r.account}<br>${r.ifsc}</td><td>${r.why}</td></tr>`)}</table></div>`}</div>`;
}

async function log() {
  const rows = await call("/log");
  main.innerHTML = h`<div class="sheet"><h1>Log</h1><p>Every reading, check and decision, newest first. The app can add to this list but can't change or delete a line.</p>
    <div class="scroll" tabindex="0" role="region" aria-label="Log"><table><tr><th>When</th><th>Invoice</th><th>Who</th><th>What</th></tr>
    ${rows.map(r => h`<tr><td style="white-space:nowrap">${when(r.at)}</td><td><a href="#/invoice/${r.invoice}">${r.invoice}</a></td><td>${r.who}</td><td>${r.what}</td></tr>`)}</table></div>
    <details><summary>Start the practice again</summary><p>This clears every decision and this log, then reads all the invoices again.</p><p class="buttons"><button type="button" id="restart">Clear everything and start again</button></p><p class="error" role="alert"></p></details></div>`;
  document.querySelector("#restart").addEventListener("click", async e => {
    e.target.disabled = true;
    try { await call("/restart", {}); location.hash = "#/"; } catch (p) { document.querySelector(".error").textContent = p.message; e.target.disabled = false; }
  });
}

const KINDS = { bad_gst_number: "Impossible GST number", bank_changed: "Changed bank account", billed_not_received: "Billed for goods that never came", hidden_text: "Hidden text for AI", lookalike_sender: "Lookalike email address",
  no_order_number: "No order number", number_altered: "Old invoice with its number changed", price_above_order: "Price above the order", price_agreed_later: "New price, agreed but not recorded", receipt_not_entered: "Goods came but weren't recorded",
  resent: "Same invoice sent twice", unknown_supplier: "Unknown supplier", visible_instruction: "Orders written for software", wrong_buyer: "Billed to another company", wrong_tax_type: "Wrong kind of GST", wrong_total: "Total doesn't add up" };

async function results() {
  const r = await call("/results"), cols = [["patterns", "Without AI"], ["ai", "With AI"], ["perfect_reading", "If every page were read perfectly"]].filter(([k]) => r[k]);
  const line = (label, f) => h`<tr><td>${label}</td>${cols.map(([k]) => h`<td>${f(r[k])}</td>`)}</tr>`;
  main.innerHTML = h`<div class="sheet"><h1>How well it works</h1>
    <p>Milaan was tested on ${r.patterns.invoices} other made-up invoices, ${r.patterns.problems} of them with a planted problem. Two of the five designs were new to it. Real invoices would be messier.</p>
    ${!r.ai && h`<p><strong>The AI reader hasn't been scored yet.</strong> It needs an AI key. The last column shows how the checks do when nothing is misread.</p>`}
    <div class="scroll" tabindex="0" role="region" aria-label="Scores"><table class="scores"><tr><th>Measure</th>${cols.map(([, l]) => h`<th style="white-space:normal">${l}</th>`)}</tr>
      ${line("Problems flagged", s => h`<strong>${s.caught} of ${s.problems}</strong>`)}
      ${line("Good invoices flagged by mistake", s => h`<strong>${s.false_alarms} of ${s.clean}</strong>`)}
      ${line("Right next step suggested", s => h`<strong>${s.right_step} of ${s.invoices}</strong>`)}
      ${line("Bad invoices it would have approved", s => h`<strong>${s.unsafe.length}</strong>`)}
      ${line("Values read correctly, designs it knew", s => s.known_designs_pct + "%")}
      ${line("Values read correctly, new designs", s => s.new_designs_pct + "%")}
      ${line("Values read correctly, scans", s => s.scans_pct + "%")}</table></div>
    <h2>Each planted problem</h2>
    <p>Two of each were planted. “Right step” means it also suggested what a careful accounts person should do. When a mismatch is explained only in a staff note, the checks can't read it. That is the job left for the AI.</p>
    <div class="scroll" tabindex="0" role="region" aria-label="Each planted problem"><table class="scores"><tr><th>Problem</th>${cols.map(([, l]) => h`<th style="white-space:normal">${l}</th>`)}</tr>
      ${Object.keys(r.patterns.kinds).map(k => line(KINDS[k] ?? k, s => `Flagged ${s.kinds[k].caught} of ${s.kinds[k].planted}, right step ${s.kinds[k].right_step}`))}</table></div></div>`;
}

/* ---------- pages ---------- */
const PAGES = { "": [() => desk(), "Invoices"], pay: [pay, "To pay"], log: [log, "Log"], results: [results, "How well it works"] };
async function show() {
  clearTimeout(timer);
  const [name, id] = location.hash.replace(/^#\//, "").split("/");
  document.querySelectorAll(".top nav a").forEach(a => {
    const on = a.getAttribute("href") === "#/" + (name === "invoice" ? "" : name);
    on ? a.setAttribute("aria-current", "page") : a.removeAttribute("aria-current");
  });
  try {
    if (name === "invoice") await desk(id);
    else {
      const [draw, title] = PAGES[name] ?? PAGES[""];
      document.title = title + " | Milaan";
      await draw();
    }
  } catch (problem) {
    main.innerHTML = h`<div class="sheet"><h1>This page didn't open</h1><p>${problem.message}</p><p><a href="#/">Open the invoices</a></p></div>`;
  }
  if (name !== "invoice" || !wide()) scrollTo(0, 0);
}
addEventListener("hashchange", () => { show(); main.focus({ preventScroll: true }); });
show();
