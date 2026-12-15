"use strict";

const workspace = document.querySelector(".workspace");
const csrf = document.querySelector('meta[name="csrf-token"]').content;
const toggle = document.getElementById("toggle");
if (toggle) {
  toggle.hidden = false;
  toggle.onclick = () => {
    toggle.setAttribute("aria-expanded", toggle.getAttribute("aria-expanded") !== "true");
  };
}

function showError(form, message) {
  let error = form.querySelector('[role="alert"]');
  if (!error) {
    error = document.createElement("p");
    error.setAttribute("role", "alert");
    form.append(error);
  }
  error.textContent = message;
}

async function submit(event) {
  event.preventDefault();
  const form = event.currentTarget;
  const button = form.querySelector("button");
  const data = Object.fromEntries(new FormData(form));
  if (!form.hasAttribute("data-session")) data.version = Number(workspace.dataset.version);
  if (data.note === "") delete data.note;
  if ("due_at" in data) {
    if (data.due_at === form.elements.due_at.defaultValue) delete data.due_at;
    else if (!data.due_at) data.due_at = null;
  }
  button.disabled = true;
  try {
    const response = await fetch(form.action, {
      method: "POST",
      mode: "same-origin",
      headers: {"Content-Type": "application/json", "X-CSRFToken": csrf},
      body: JSON.stringify(data),
    });
    if (!response.ok) {
      const error = await response.json();
      const messages = Object.values(error.fields || {}).flat();
      showError(form, messages.join(" ") || error.message || "Refresh the queue and try again.");
      return;
    }
    const url = new URL(location.href);
    if (form.hasAttribute("data-session")) {
      url.search = "";
      url.hash = "";
    } else {
      url.searchParams.set("ticket", workspace.dataset.ticket);
      url.hash = "job";
    }
    // A hash-only navigation would leave the old ticket version on screen.
    history.replaceState(null, "", url);
    location.reload();
  } catch {
    showError(form, "Could not confirm the change. Refresh before trying again.");
  } finally {
    button.disabled = false;
  }
}

for (const form of document.querySelectorAll('form[method="post"]')) {
  form.addEventListener("submit", submit);
}
window.addEventListener("pageshow", event => {
  if (event.persisted) location.reload();
});
