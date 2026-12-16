"use strict";

const suggest = document.querySelector("#suggest");
if (suggest) {
  const fields = suggest.form.elements;
  const hint = fields.category_hint;
  const apply = document.querySelector("#apply-suggestion");
  const status = document.querySelector("#suggestion");
  const words = language === "ta" ? {
    checking: "படத்தைச் சரிபார்க்கிறது…",
    manual: "பரிந்துரை கிடைக்கவில்லை. வகையை நீங்களே தேர்வு செய்யவும்.",
    suggested: "பரிந்துரைக்கப்பட்ட வகை · ",
  } : {
    checking: "Checking image…",
    manual: "No suggestion available. Choose a category below.",
    suggested: "Suggested category · ",
  };
  let pending;

  function resetSuggestion() {
    pending?.abort();
    pending = null;
    status.textContent = "";
    apply.hidden = true;
    hint.disabled = true;
    hint.value = "";
    suggest.disabled = !fields.images.files.length;
  }

  fields.images.addEventListener("change", resetSuggestion);
  fields.category.addEventListener("change", () => {
    if (hint.value) hint.disabled = false;
  });
  resetSuggestion();

  suggest.onclick = async () => {
    resetSuggestion();
    const file = fields.images.files[0];
    if (!file || file.size > 5 * 1024 ** 2) {
      status.textContent = text.photos;
      return;
    }
    const data = new FormData();
    data.append("photo", file, "sample");
    const request = new AbortController();
    pending = request;
    const timeout = setTimeout(() => request.abort(), 10000);
    suggest.disabled = true;
    status.textContent = words.checking;
    try {
      const reply = await api("ai/classify/", {
        method: "POST", body: data, signal: request.signal,
      });
      if (pending !== request) return;
      const option = Array.from(fields.category.options).find(
        item => item.value === reply.suggestion?.category
      );
      if (!option) {
        status.textContent = words.manual;
        return;
      }
      hint.value = reply.category_hint;
      status.textContent = words.suggested + option.text;
      apply.hidden = false;
      apply.onclick = () => {
        fields.category.value = option.value;
        fields.category.dispatchEvent(new Event("change"));
        fields.category.focus();
      };
    } catch {
      if (pending === request) status.textContent = words.manual;
    } finally {
      clearTimeout(timeout);
      if (pending === request) {
        pending = null;
        suggest.disabled = false;
      }
    }
  };
}
