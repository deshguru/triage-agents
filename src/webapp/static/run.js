// Submits the feedback widget and shows an agent run as it happens.
//
// The stream is read with fetch and not with EventSource: EventSource hides the server's message
// when a run is refused, and it reconnects on its own, which would start a second run.

const runBox = document.getElementById("run");

function line(text, className) {
  const p = document.createElement("p");
  p.textContent = text;
  if (className) p.className = className;
  runBox.append(p);
  return p;
}

function link(href, text) {
  const a = document.createElement("a");
  a.href = href;
  a.textContent = text;
  runBox.append(a);
}

function itemLink(itemId) {
  const itemPage = `/queue/${itemId}`;
  link(itemPage, location.pathname === itemPage ? "Refresh this page" : `Open ${itemId}`);
}

async function check(response) {
  if (response.ok) return response;
  const body = await response.json().catch(() => ({}));
  throw new Error(typeof body.detail === "string" ? body.detail : `error ${response.status}`);
}

function show(kind, data, itemId) {
  if (kind === "tool") line(data.name, "tool");
  if (kind === "error") line(`The run failed: ${data.message}`, "error");
  if (kind === "reply") line(data.text, "reply");
  if (kind === "trace") link(data.url, "Open the trace"); // arrives a little after the reply
  if (kind === "reply" || kind === "error") itemLink(itemId);
}

async function run(itemId, mode) {
  const status = line(`${itemId}: the agent is working…`, "status");
  let finished = false;
  try {
    const url = `/api/items/${itemId}/run?mode=${mode}`;
    const response = await check(await fetch(url, { method: "POST" }));
    const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
    let buffer = "";
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      buffer += value;
      const blocks = buffer.split("\n\n");
      buffer = blocks.pop();
      for (const block of blocks) {
        const [, kind, data] = block.match(/^event: (.*)\ndata: (.*)$/);
        if (kind !== "tool") {
          finished = true;
          status.textContent = itemId;
        }
        show(kind, JSON.parse(data), itemId);
      }
    }
    if (!finished) throw new Error("the connection was lost");
  } catch (e) {
    if (finished) return; // only the trace link is missing
    // The feedback is saved, so point to the item: its page has a button to try again.
    line(`The run didn't finish: ${e.message}`, "error");
    itemLink(itemId);
  } finally {
    status.textContent = itemId;
  }
}

// Runs an action with its button disabled, and shows any failure in the run box.
async function guarded(button, action) {
  runBox.replaceChildren();
  runBox.hidden = false;
  button.disabled = true;
  try {
    await action();
  } catch (e) {
    line(`Sorry, that didn't work: ${e.message}`, "error");
  } finally {
    button.disabled = false;
  }
}

for (const [id, mode] of [["triage", "triage"], ["recheck", "analysis"]]) {
  const button = document.getElementById(id);
  button?.addEventListener("click", () => {
    guarded(button, () => run(button.dataset.itemId, mode));
  });
}

const reset = document.getElementById("reset");
if (reset) {
  reset.addEventListener("click", () => {
    guarded(reset, async () => {
      await check(await fetch("/api/reset", { method: "POST" }));
      location.reload();
    });
  });
}

const form = document.getElementById("feedback");
if (form) {
  for (const preset of form.querySelectorAll(".preset")) {
    preset.addEventListener("click", () => {
      form.rating.value = preset.dataset.rating;
      form.comment.value = preset.dataset.comment;
      form.submitter_email.value = preset.dataset.email;
    });
  }
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    guarded(form.querySelector("[type=submit]"), async () => {
      const response = await check(await fetch("/api/feedback", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          page_url: form.dataset.pageUrl,
          rating: form.rating.value,
          comment: form.comment.value,
          submitter_email: form.submitter_email.value,
        }),
      }));
      await run((await response.json()).item_id, "triage");
    });
  });
}
