const $ = (id) => document.getElementById(id);
const ORDER = ["plan", "approval", "act", "reflect"];
const LABELS = {
  queued: "Queued", running: "On the way", waiting_for_approval: "Stopped: needs approval",
  done: "Delivered", failed: "Failed", lost: "Expired after a server restart",
};
let current = null, timer = null, staffKey = "";

async function api(path, options = {}) {
  const headers = { "Content-Type": "application/json", "X-Admin-Key": staffKey };
  const response = await fetch(path, { ...options, headers });
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new Error(typeof body.detail === "string" ? body.detail : "Request failed. Try again.");
  }
  return response.json();
}

function el(tag, text, className) {
  const node = document.createElement(tag);
  if (text) node.textContent = text;   // textContent keeps ticket text from running as HTML
  if (className) node.className = className;
  return node;
}

function draw(data) {
  $("state").textContent = LABELS[data.status] || data.status;
  const steps = data.steps || [];
  const last = steps[steps.length - 1];
  const waiting = data.status === "waiting_for_approval";
  let active = null;
  if (data.status === "running" || data.status === "queued") {
    active = !last || last === "reflect" ? "plan"
      : last === "plan" ? (data.tool === "issue_refund" ? "approval" : "act")
      : last === "approval" ? "act" : "reflect";
  }
  document.querySelectorAll("#route li").forEach((station) => {
    const step = station.dataset.step;
    const passed = steps.includes(step);
    const skipped = step === "approval" && !passed && steps.includes("act");
    station.className = waiting && step === "approval" ? "hold"
      : step === active ? "current" : passed ? "done" : skipped ? "skipped" : "";
  });
  $("gate").hidden = !waiting;
  if (waiting) {
    const { order_id, amount } = data.action.args;
    $("gateText").textContent = `Refund Rs ${amount} for order ${order_id}?`;
  }
  $("reply").hidden = !data.reply;
  $("reply").textContent = data.reply || "";
}

async function loadLogs(id) {
  const logs = await api(`/tickets/${id}/logs`);
  if (id !== current) return;
  $("logs").replaceChildren(...logs.map((log) => {
    const item = el("li");
    item.append(el("b", log.step), el("pre", JSON.stringify(log.data, null, 1)));
    return item;
  }));
}

async function loadQueue() {
  const tickets = await api("/tickets");
  if (!tickets.length) return;
  $("queue").replaceChildren(...tickets.map((ticket) => {
    const item = el("li");
    const button = el("button", ticket.text);
    button.onclick = () => watch(ticket.id);
    item.append(button);
    return item;
  }));
}

async function poll(id) {
  clearTimeout(timer);
  try {
    const data = await api(`/tickets/${id}`);
    if (id !== current) return;
    draw(data);
    $("error").textContent = "";
    await loadLogs(id).catch(() => {});   // needs the staff key on a public deploy
    if (["running", "queued"].includes(data.status)) timer = setTimeout(() => poll(id), 1200);
  } catch (error) {
    $("error").textContent = error.message;
  }
}

function watch(id) {
  current = id;
  draw({ status: "queued" });
  poll(id);
}

$("samples").onclick = (event) => {
  if (event.target.dataset.text) $("text").value = event.target.dataset.text;
};

$("ticketForm").onsubmit = async (event) => {
  event.preventDefault();
  $("send").disabled = true;
  try {
    const { ticket_id } = await api("/tickets", { method: "POST", body: JSON.stringify({ text: $("text").value }) });
    $("text").value = "";
    watch(ticket_id);
    loadQueue().catch(() => {});
  } catch (error) {
    $("error").textContent = error.message;
  }
  $("send").disabled = false;
};

$("gate").onclick = async (event) => {
  const choice = event.target.dataset.approve;
  if (!choice) return;
  const buttons = $("gate").querySelectorAll("button");
  buttons.forEach((b) => (b.disabled = true));
  try {
    await api(`/tickets/${current}/approve`, { method: "POST", body: JSON.stringify({ approved: choice === "true" }) });
    poll(current);
  } catch (error) {
    $("error").textContent = error.message;
  }
  buttons.forEach((b) => (b.disabled = false));
};

$("keyForm").onsubmit = async (event) => {
  event.preventDefault();
  staffKey = $("key").value;
  try {
    await loadQueue();
    $("error").textContent = "";
    if (current) poll(current);
  } catch (error) {
    $("error").textContent = error.message;
  }
};

api("/config").then(({ needs_key }) => {
  $("keyForm").hidden = !needs_key;
  if (!needs_key) loadQueue();
});
