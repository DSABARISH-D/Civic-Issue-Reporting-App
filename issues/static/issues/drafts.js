"use strict";

// Offline report drafts, scoped to one account on this device.
// A draft belongs to exactly one signed-in resident: it is stored under
// their account id, restored only for that account, and cleared on logout
// or successful submission. Photos are never stored (file inputs cannot be
// restored safely); the resident re-attaches them before sending.
(function (global) {
  const PREFIX = "civicconnect:draft:";
  const MAX_AGE_MS = 7 * 24 * 60 * 60 * 1000;

  function storageKey(accountId) {
    return accountId ? PREFIX + accountId : null;
  }

  function saveDraft(storage, accountId, draft, now = Date.now()) {
    const key = storageKey(accountId);
    if (!key || !draft) return false;
    try {
      storage.setItem(key, JSON.stringify({ ...draft, savedAt: now }));
      return true;
    } catch {
      return false; // storage full or blocked: reporting still works online
    }
  }

  function loadDraft(storage, accountId, now = Date.now()) {
    const key = storageKey(accountId);
    if (!key) return null;
    try {
      const raw = storage.getItem(key);
      if (!raw) return null;
      const draft = JSON.parse(raw);
      if (!draft || typeof draft !== "object" || now - draft.savedAt > MAX_AGE_MS) {
        storage.removeItem(key);
        return null;
      }
      return draft;
    } catch {
      return null;
    }
  }

  function clearDraft(storage, accountId) {
    const key = storageKey(accountId);
    if (key) storage.removeItem(key);
  }

  function clearAllDrafts(storage) {
    const keys = [];
    for (let i = 0; i < storage.length; i += 1) {
      const key = storage.key(i);
      if (key && key.startsWith(PREFIX)) keys.push(key);
    }
    keys.forEach((key) => storage.removeItem(key));
    return keys.length;
  }

  const api = { PREFIX, MAX_AGE_MS, storageKey, saveDraft, loadDraft, clearDraft, clearAllDrafts };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  global.CivicDrafts = api;
})(typeof window !== "undefined" ? window : globalThis);
