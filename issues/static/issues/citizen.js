"use strict";

const csrf = document.querySelector('meta[name="csrf-token"]')?.content;
const language = document.body.dataset.language;
const text = {
  en: {
    error: "Please check the form and try again.",
    invalid: "Check this field.",
    photos: "Choose up to 3 JPEG, PNG or WebP photos of up to 5 MiB each.",
    network: "Could not confirm the request. Retry without changing the form.",
    queued: "You appear to be offline. Your report is saved on this device and will send automatically when the connection returns.",
    sending: "Connection restored. Sending your saved report…",
    saved: "Saved.",
    sent: "Check your local development mail for the code.",
  },
  ta: {
    error: "படிவத்தைச் சரிபார்த்து மீண்டும் முயலவும்.",
    invalid: "இந்தப் புலத்தைச் சரிபார்க்கவும்.",
    photos: "5 MiB வரை உள்ள 3 JPEG, PNG அல்லது WebP படங்களை மட்டும் தேர்ந்தெடுக்கவும்.",
    network: "கோரிக்கையை உறுதி செய்ய முடியவில்லை. படிவத்தை மாற்றாமல் மீண்டும் முயலவும்.",
    queued: "நீங்கள் ஆஃப்லைனில் உள்ளீர்கள். உங்கள் புகார் இந்தச் சாதனத்தில் சேமிக்கப்பட்டு, இணைப்பு திரும்பியதும் தானாக அனுப்பப்படும்.",
    sending: "இணைப்பு திரும்பியது. சேமித்த புகாரை அனுப்புகிறோம்…",
    saved: "சேமிக்கப்பட்டது.",
    sent: "குறியீட்டிற்காக உள்ளூர் மேம்பாட்டு மின்னஞ்சலைப் பார்க்கவும்.",
  },
}[language];

function toast(message) {
  const box = document.querySelector(".toast");
  box.textContent = message;
  box.hidden = false;
  clearTimeout(box.timer);
  box.timer = setTimeout(() => { box.hidden = true; }, 4500);
}

async function api(path, options = {}) {
  const headers = {"X-CSRFToken": csrf, ...(options.headers || {})};
  const response = await fetch("/api/v1/" + path, {
    mode: "same-origin",
    credentials: "same-origin",
    ...options,
    headers,
  });
  if (!response.ok) {
    let error = {};
    try { error = await response.json(); } catch {}
    const message = language === "ta" ? text.error : error.message || text.error;
    throw Object.assign(new Error(message), {fields: error.fields || {}});
  }
  const body = await response.text();
  return body ? JSON.parse(body) : null;
}

function jsonForm(form) {
  return Object.fromEntries(new FormData(form));
}

function showError(form, error) {
  let first;
  for (const [name, messages] of Object.entries(error.fields || {})) {
    const input = form.elements.namedItem(name);
    if (!input) continue;
    const note = document.createElement("span");
    note.className = "field-error";
    note.id = form.id + "-" + name + "-error";
    note.textContent = language === "en" && Array.isArray(messages)
      ? messages.join(" ") : text.invalid;
    input.after(note);
    input.setAttribute("aria-invalid", "true");
    input.setAttribute("aria-errormessage", note.id);
    first ||= input;
  }
  first?.focus();
  toast(error instanceof TypeError ? text.network : error.message);
}

function handle(form, action) {
  form.addEventListener("submit", async event => {
    event.preventDefault();
    form.querySelectorAll(".field-error").forEach(note => note.remove());
    form.querySelectorAll("[aria-invalid]").forEach(input => {
      input.removeAttribute("aria-invalid");
      input.removeAttribute("aria-errormessage");
    });
    const button = event.submitter || form.querySelector("button:not([type=button])");
    button.disabled = true;
    try {
      await action();
    } catch (error) {
      showError(form, error);
    } finally {
      button.disabled = false;
    }
  });
}

const login = document.querySelector("#login-form");
if (login) handle(login, async () => {
  await api("auth/login/", {
    method: "POST",
    headers: {"Content-Type": "application/json"},
    body: JSON.stringify(jsonForm(login)),
  });
  const next = document.querySelector(".account-layout").dataset.next;
  location.assign(next + (location.search.includes("lang=") ? "?lang=" + language : ""));
});

const register = document.querySelector("#register-form");
if (register) handle(register, async () => {
  await api("auth/register/", {
    method: "POST",
    headers: {"Content-Type": "application/json"},
    body: JSON.stringify(jsonForm(register)),
  });
  document.querySelector("#verify").open = true;
  document.querySelector("#verify-form textarea").focus();
  toast(text.sent);
});

const verify = document.querySelector("#verify-form");
if (verify) handle(verify, async () => {
  await api("auth/verify-email/", {
    method: "POST",
    headers: {"Content-Type": "application/json"},
    body: JSON.stringify({...jsonForm(verify), language}),
  });
  verify.reset();
  toast(text.saved);
  document.querySelector("#login-form input[name=email]").focus();
});

const reset = document.querySelector("#reset-form");
if (reset) handle(reset, async () => {
  await api("auth/password-reset/", {
    method: "POST",
    headers: {"Content-Type": "application/json"},
    body: JSON.stringify(jsonForm(reset)),
  });
  toast(text.sent);
});

const resetConfirm = document.querySelector("#reset-confirm-form");
if (resetConfirm) handle(resetConfirm, async () => {
  await api("auth/password-reset/confirm/", {
    method: "POST",
    headers: {"Content-Type": "application/json"},
    body: JSON.stringify(jsonForm(resetConfirm)),
  });
  resetConfirm.reset();
  toast(text.saved);
});

const profile = document.querySelector("#profile-form");
if (profile) handle(profile, async () => {
  const data = await api("profile/", {
    method: "PATCH",
    headers: {"Content-Type": "application/json"},
    body: JSON.stringify(jsonForm(profile)),
  });
  toast(text.saved);
  if (data.language !== language) location.assign("?lang=" + data.language);
});

document.querySelector("#logout")?.addEventListener("click", async () => {
  try {
    await api("auth/logout/", {method: "POST"});
    // Shared-device safety: no draft survives sign-out.
    window.CivicDrafts?.clearAllDrafts(localStorage);
    location.assign("/");
  } catch (error) {
    toast(error.message);
  }
});

const report = document.querySelector("#report-form");
if (report) {
  const fields = report.elements;
  const accountId = document.body.dataset.account;
  const draftFields = ["title", "description", "latitude", "longitude", "address", "category"];
  let key;
  const savedDraft = window.CivicDrafts?.loadDraft(localStorage, accountId);
  if (savedDraft) {
    for (const name of draftFields) {
      if (savedDraft[name] != null && fields[name]) fields[name].value = savedDraft[name];
    }
    key = savedDraft.key || undefined;
    document.querySelector("#draft-notice").hidden = false;
  }
  const persistDraft = (pending = false) => {
    key ||= crypto.randomUUID();
    const draft = {key, pending};
    for (const name of draftFields) draft[name] = fields[name]?.value ?? "";
    window.CivicDrafts?.saveDraft(localStorage, accountId, draft);
  };
  report.addEventListener("input", () => persistDraft(false));
  document.querySelector("#discard-draft")?.addEventListener("click", () => {
    window.CivicDrafts?.clearDraft(localStorage, accountId);
    report.reset();
    key = undefined;
    document.querySelector("#draft-notice").hidden = true;
  });
  const picker = document.querySelector("#picker");
  const frame = picker.querySelector("iframe");
  document.querySelector("#choose-map").onclick = () => {
    picker.showModal();
    if (!frame.hasAttribute("src")) frame.src = frame.dataset.src;
  };
  picker.querySelector("button").onclick = () => picker.close();
  window.addEventListener("message", event => {
    if (!picker.open || event.origin !== location.origin || event.source !== frame.contentWindow) return;
    if (event.data?.type !== "civic-pin") return;
    const {latitude, longitude, address} = event.data;
    fields.latitude.value = latitude;
    fields.longitude.value = longitude;
    fields.address.value = address;
    picker.close();
    fields.address.focus();
  });

  const preview = document.querySelector("#preview");
  const submit = document.querySelector("#submit");
  const edit = document.querySelector("#edit");
  handle(report, () => {
    const photos = Array.from(fields.images.files);
    if (photos.length > 3 || photos.some(photo => photo.size > 5 * 1024 ** 2 ||
        !["image/jpeg", "image/png", "image/webp"].includes(photo.type))) {
      fields.images.focus();
      throw new Error(text.photos);
    }
    for (const field of [fields.title, fields.description]) {
      if (!field.value.trim()) {
        field.focus();
        throw new Error(text.invalid);
      }
    }
    document.querySelector("#summary-title").textContent = fields.title.value;
    document.querySelector("#summary-description").textContent = fields.description.value;
    document.querySelector("#summary-category").textContent = fields.category.selectedOptions[0].text;
    document.querySelector("#summary-location").textContent =
      [fields.address.value, fields.latitude.value, fields.longitude.value].filter(Boolean).join(", ");
    document.querySelector("#summary-photos").textContent = photos.length;
    preview.showModal();
  });
  edit.onclick = () => preview.close();
  preview.oncancel = event => {
    if (submit.disabled) event.preventDefault();
  };
  const offlineNotice = document.querySelector("#offline-notice");
  const sendReport = async () => {
    // The receipt can be lost after a successful submission. Retry the same
    // draft with the same idempotency key so it can never duplicate.
    key ||= crypto.randomUUID();
    const data = new FormData(report);
    if (!fields.images.files.length) data.delete("images");
    const result = await api("issues/", {
      method: "POST", headers: {"Idempotency-Key": key}, body: data,
    });
    window.CivicDrafts?.clearDraft(localStorage, accountId);
    location.replace("/reports/" + result.id + "/?lang=" + language);
  };
  submit.onclick = async () => {
    submit.disabled = edit.disabled = true;
    try {
      if (!navigator.onLine) throw new TypeError("offline");
      await sendReport();
    } catch (error) {
      preview.close();
      submit.disabled = edit.disabled = false;
      if (error instanceof TypeError) {
        // Offline or unreachable: queue the draft for automatic retry.
        persistDraft(true);
        offlineNotice.textContent = text.queued;
        offlineNotice.hidden = false;
        toast(text.queued);
      } else {
        showError(report, error);
      }
    }
  };
  window.addEventListener("online", async () => {
    const pending = window.CivicDrafts?.loadDraft(localStorage, accountId);
    if (!pending?.pending) return;
    offlineNotice.textContent = text.sending;
    offlineNotice.hidden = false;
    try {
      await sendReport();
    } catch (error) {
      if (!(error instanceof TypeError)) showError(report, error);
    }
  });
  if (savedDraft?.pending) {
    offlineNotice.textContent = text.queued;
    offlineNotice.hidden = false;
  }
}

const detail = document.querySelector("[data-issue]");
if (detail) {
  for (const form of detail.querySelectorAll("form[data-action]")) {
    handle(form, async () => {
      const data = {...jsonForm(form), version: Number(detail.dataset.version)};
      if ("rating" in data) data.rating = Number(data.rating);
      await api("issues/" + detail.dataset.issue + "/" + form.dataset.action + "/", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify(data),
      });
      location.reload();
    });
  }
}

for (const button of document.querySelectorAll(".mark-read")) {
  button.addEventListener("click", async () => {
    const update = button.closest("[data-notification]");
    button.disabled = true;
    try {
      await api("notifications/" + update.dataset.notification + "/read/", {method: "POST"});
      update.classList.remove("unread");
      const count = document.querySelector(".count");
      if (count) {
        count.textContent = Number(count.textContent) - 1;
        if (count.textContent === "0") count.remove();
      }
      update.querySelector("a").focus();
      button.remove();
    } catch (error) {
      button.disabled = false;
      toast(error.message);
    }
  });
}
