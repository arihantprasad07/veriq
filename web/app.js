import { config } from "/config.js";

const app = document.querySelector("#app");
const overlay = document.querySelector("#result");
const state = {
  token: null,
  user: null,
  camera: null,
  detector: null,
  scanTimer: 0,
  lastScan: "",
  lastScanAt: 0,
  clearTimer: 0,
  timers: [],
  simulatedOffline: false,
  networkOffline: false,
  syncReport: null,
  syncBusy: false,
  currentInput: null,
  rosterUpdated: 0,
};

function groupsFrom(value) {
  if (Array.isArray(value)) return value.map(String);
  if (typeof value !== "string") return [];
  const text = value.trim();
  try {
    const parsed = JSON.parse(text);
    if (Array.isArray(parsed)) return parsed.map(String);
  } catch (_) {  }
  return text.replace(/[\[\]]/g, "").split(/[\s,]+/).filter(Boolean);
}

function restoreSession() {
  try {
    state.token = sessionStorage.getItem("veriq-token");
    const saved = sessionStorage.getItem("veriq-user");
    state.user = saved ? JSON.parse(saved) : null;
  } catch (_) { state.token = null; state.user = null; }
}

function saveSession(token, user) {
  state.token = token; state.user = user;
  try {
    sessionStorage.setItem("veriq-token", token);
    sessionStorage.setItem("veriq-user", JSON.stringify(user));
  } catch (_) {  }
}

function clearSession() {
  state.token = null; state.user = null;
  try { sessionStorage.removeItem("veriq-token"); sessionStorage.removeItem("veriq-user"); } catch (_) {  }
  location.hash = "#/login";
}

function el(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined && text !== null) node.textContent = String(text);
  if (className) node.className = className;
  return node;
}

function button(text, className = "button") {
  const node = el("button", text, className); node.type = "button"; return node;
}

function apiUrl(path) { return `${config.apiBase.replace(/\/$/, "")}${path}`; }

async function api(path, options = {}) {
  const headers = new Headers(options.headers || {});
  if (options.body && !headers.has("content-type")) headers.set("content-type", "application/json");
  if (state.token) headers.set("authorization", `Bearer ${state.token}`);
  let response;
  try { response = await fetch(apiUrl(path), { ...options, headers }); }
  catch (error) { state.networkOffline = true; updateConnection(); throw error; }
  const data = await response.json().catch(() => ({}));
  if (response.status === 401) clearSession();
  return { status: response.status, ok: response.ok, data };
}

function jsonOptions(method, payload) { return { method, body: JSON.stringify(payload) }; }

const memoryStore = { roster: new Map(), queue: new Map() };
let databasePromise;
function openDatabase() {
  if (!("indexedDB" in window)) return Promise.reject(new Error("IndexedDB unavailable"));
  if (!databasePromise) databasePromise = new Promise((resolve, reject) => {
    const request = indexedDB.open("veriq-local", 1);
    request.onupgradeneeded = () => {
      const db = request.result;
      if (!db.objectStoreNames.contains("roster")) db.createObjectStore("roster", { keyPath: "reg_id" });
      if (!db.objectStoreNames.contains("queue")) db.createObjectStore("queue", { keyPath: "request_id" });
    };
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
  });
  return databasePromise;
}

function fallbackRead(store) {
  if (store === "roster") return [...memoryStore.roster.values()];
  try { return JSON.parse(localStorage.getItem("veriq-queue") || "[]"); } catch (_) { return [...memoryStore.queue.values()]; }
}

async function storeAll(store) {
  try {
    const db = await openDatabase();
    return await new Promise((resolve, reject) => {
      const request = db.transaction(store, "readonly").objectStore(store).getAll();
      request.onsuccess = () => resolve(request.result || []);
      request.onerror = () => reject(request.error);
    });
  } catch (_) { return fallbackRead(store); }
}

async function putStore(store, value) {
  if (store === "roster") memoryStore.roster.set(value.reg_id, value);
  else memoryStore.queue.set(value.request_id, value);
  try {
    const db = await openDatabase();
    await new Promise((resolve, reject) => {
      const tx = db.transaction(store, "readwrite"); tx.objectStore(store).put(value);
      tx.oncomplete = resolve; tx.onerror = () => reject(tx.error);
    });
  } catch (_) {
    if (store === "queue") {
      try {
        const items = fallbackRead("queue").filter(item => item.request_id !== value.request_id);
        items.push(value); memoryStore.queue.set(value.request_id, value);
        localStorage.setItem("veriq-queue", JSON.stringify(items));
      } catch (_) {  }
    }
  }
}

async function deleteStore(store, key) {
  if (store === "roster") memoryStore.roster.delete(key); else memoryStore.queue.delete(key);
  try {
    const db = await openDatabase();
    await new Promise((resolve, reject) => {
      const tx = db.transaction(store, "readwrite"); tx.objectStore(store).delete(key);
      tx.oncomplete = resolve; tx.onerror = () => reject(tx.error);
    });
  } catch (_) {
    if (store === "queue") {
      try {
        const items = fallbackRead("queue").filter(item => item.request_id !== key);
        memoryStore.queue.delete(key); localStorage.setItem("veriq-queue", JSON.stringify(items));
      } catch (_) {  }
    }
  }
}

async function clearStore(store) {
  if (store === "roster") memoryStore.roster.clear(); else memoryStore.queue.clear();
  try {
    const db = await openDatabase();
    await new Promise((resolve, reject) => {
      const tx = db.transaction(store, "readwrite"); tx.objectStore(store).clear();
      tx.oncomplete = resolve; tx.onerror = () => reject(tx.error);
    });
  } catch (_) {
    if (store === "queue") {
      try { localStorage.setItem("veriq-queue", "[]"); } catch (_) {  }
    }
  }
}

async function getQueue() { return storeAll("queue"); }
async function getRoster() { return storeAll("roster"); }

async function refreshRoster(silent = false) {
  if (!navigator.onLine || state.simulatedOffline) return;
  const people = []; let cursor = null;
  try {
    do {
      const query = new URLSearchParams({ limit: "500" }); if (cursor) query.set("next", cursor);
      const result = await api(`/api/roster?${query}`);
      if (!result.ok) throw new Error("Roster refresh failed");
      people.push(...result.data.items); cursor = result.data.next;
    } while (cursor);
    await clearStore("roster");
    for (const person of people) await putStore("roster", person);
    state.rosterUpdated = Date.now();
    const indicator = document.querySelector("#roster-status");
    if (indicator) indicator.textContent = `Roster updated ${new Date(state.rosterUpdated).toLocaleTimeString()}, ${people.length} people`;
  } catch (_) {
    if (!silent) {
      const indicator = document.querySelector("#roster-status");
      if (indicator) indicator.textContent = "Roster refresh failed; using the saved copy";
    }
  }
}

function isOffline() { return !navigator.onLine || state.simulatedOffline || state.networkOffline; }

function updateConnection() {
  const indicator = document.querySelector("#connection-status");
  if (!indicator) return;
  indicator.textContent = isOffline() ? `Offline · ${memoryQueueCount} queued` : `Online · ${memoryQueueCount} queued`;
  indicator.className = `pill ${isOffline() ? "offline" : "online"}`;
}
let memoryQueueCount = 0;
async function refreshQueueCount() { memoryQueueCount = (await getQueue()).length; updateConnection(); }

function renderSyncReport() {
  const holder = document.querySelector("#sync-report");
  if (!holder || !state.syncReport) return;
  holder.replaceChildren();
  holder.append(el("h2", "Sync report"));
  holder.append(el("p", `${state.syncReport.accepted} accepted · ${state.syncReport.flagged.length} need review`));
  for (const item of state.syncReport.flagged) holder.append(el("p", `${item.result}: ${item.name || item.reg_id || "Unknown attendee"}`));
}

async function flushQueue() {
  if (state.syncBusy || isOffline()) return;
  state.syncBusy = true;
  const report = { accepted: 0, flagged: [] };
  try {
    const queued = await getQueue();
    for (const item of queued) {
      let result;
      try { result = await api("/api/checkin", jsonOptions("POST", item)); }
      catch (_) { state.networkOffline = true; break; }
      const data = result.data;
      if (result.status === 200 && ["success", "duplicate", "invalid", "not_found"].includes(data.result)) {
        await deleteStore("queue", item.request_id);
        if (data.result === "success") report.accepted += 1;
        else report.flagged.push({ result: data.result, name: data.attendee?.name, reg_id: item.reg_id });
      } else break;
    }
    if (report.accepted || report.flagged.length) {
      state.syncReport = report;
      renderSyncReport();
    }
  } finally {
    state.syncBusy = false;
    await refreshQueueCount();
  }
}

function storeTimeout(fn, ms) { const id = setTimeout(fn, ms); state.timers.push(id); return id; }
function clearViewResources() {
  for (const id of state.timers) { clearTimeout(id); clearInterval(id); }
  state.timers = [];
  clearTimeout(state.scanTimer); state.scanTimer = 0;
  stopCamera();
  overlay.hidden = true; overlay.className = "result-overlay";
  clearTimeout(state.clearTimer);
}

function inputField(labelText, name, type = "text", required = true) {
  const label = el("label", undefined, "field"); label.append(el("span", labelText));
  const input = document.createElement("input"); input.name = name; input.type = type; input.required = required;
  if (type === "email") input.autocomplete = "email";
  if (name === "password") input.autocomplete = "current-password";
  label.append(input); return { label, input };
}

function renderRegister() {
  const panel = el("section", undefined, "panel stack");
  panel.append(el("h1", "Register for the event"), el("p", "Create a signed QR pass. Keep the downloaded pass for check-in."));
  const form = document.createElement("form"); form.className = "stack";
  const name = inputField("Full name", "name"); const email = inputField("Email address", "email", "email");
  form.noValidate = true;
  name.input.id = "register-name"; email.input.id = "register-email";
  const nameError = el("span", "", "error"); nameError.id = "register-name-error";
  const emailError = el("span", "", "error"); emailError.id = "register-email-error";
  name.input.setAttribute("aria-describedby", nameError.id); email.input.setAttribute("aria-describedby", emailError.id);
  name.label.append(nameError); email.label.append(emailError);
  const validateName = () => {
    const invalid = !name.input.value.trim();
    nameError.textContent = invalid ? "Enter your name." : "";
    if (invalid) name.input.setAttribute("aria-invalid", "true"); else name.input.removeAttribute("aria-invalid");
    return !invalid;
  };
  const validateEmail = () => {
    const invalid = !email.input.value.trim() || !email.input.validity.valid;
    emailError.textContent = invalid ? "Enter a valid email address." : "";
    if (invalid) email.input.setAttribute("aria-invalid", "true"); else email.input.removeAttribute("aria-invalid");
    return !invalid;
  };
  name.input.addEventListener("input", () => { if (name.input.getAttribute("aria-invalid") === "true") validateName(); });
  email.input.addEventListener("input", () => { if (email.input.getAttribute("aria-invalid") === "true") validateEmail(); });
  form.append(name.label, email.label);
  const submit = button("Create pass"); submit.type = "submit"; form.append(submit);
  const message = el("p", "", "message"); form.append(message);
  const passContainer = el("div", undefined, "stack"); panel.append(form, passContainer);
  let passImageUrl = null;
  form.addEventListener("submit", async event => {
    event.preventDefault();
    passContainer.replaceChildren(); message.className = "message"; message.textContent = "";
    if (passImageUrl) { URL.revokeObjectURL(passImageUrl); passImageUrl = null; }
    const nameValid = validateName(); const emailValid = validateEmail();
    if (!nameValid || !emailValid) { (nameValid ? email.input : name.input).focus(); return; }
    submit.disabled = true; message.textContent = "Registering…";
    try {
      const result = await api("/api/register", jsonOptions("POST", { name: name.input.value, email: email.input.value }));
      if (result.status !== 201) throw new Error(result.data.message || "Registration failed");
      message.textContent = "";
      const passCard = el("section", undefined, "card stack");
      passCard.append(el("h2", `Registration ${result.data.reg_id} is ready.`));
      const image = document.createElement("img"); image.className = "qr"; image.alt = `QR pass for ${result.data.reg_id}`;
      passImageUrl = URL.createObjectURL(new Blob([result.data.qr_svg], { type: "image/svg+xml" })); image.src = passImageUrl; passCard.append(image);
      const download = button("Download pass"); download.addEventListener("click", () => {
        const url = URL.createObjectURL(new Blob([result.data.qr_svg], { type: "image/svg+xml" }));
        const link = document.createElement("a"); link.href = url; link.download = `${result.data.reg_id}.svg`; link.click(); URL.revokeObjectURL(url);
      });
      const downloadRow = el("div", undefined, "button-row"); downloadRow.append(download); passCard.append(downloadRow);
      passCard.append(el("p", "QR token", "muted small"), el("pre", result.data.qr_token, "token"));
      passContainer.replaceChildren(passCard);
      form.reset();
      passContainer.scrollIntoView({ block: "center" });
    } catch (error) { message.textContent = error instanceof TypeError ? "The server could not be reached." : error.message; message.className = "message error"; }
    finally { submit.disabled = false; }
  });
  app.replaceChildren(panel);
}

async function cognitoLogin(username, password, newPassword = null, challengeSession = null) {
  const endpoint = `https:${"//"}cognito-idp.${encodeURIComponent(config.region)}.amazonaws.com/`;
  const target = newPassword ? "RespondToAuthChallenge" : "InitiateAuth";
  const request = newPassword
    ? { ChallengeName: "NEW_PASSWORD_REQUIRED", ClientId: config.clientId, Session: challengeSession, ChallengeResponses: { USERNAME: username, NEW_PASSWORD: newPassword } }
    : { AuthFlow: "USER_PASSWORD_AUTH", ClientId: config.clientId, AuthParameters: { USERNAME: username, PASSWORD: password } };
  const response = await fetch(endpoint, { method: "POST", headers: { "content-type": "application/x-amz-json-1.1", "x-amz-target": `AWSCognitoIdentityProviderService.${target}` }, body: JSON.stringify(request) });
  const data = await response.json();
  if (!response.ok) throw new Error(data.message || "Sign-in failed");
  if (data.ChallengeName === "NEW_PASSWORD_REQUIRED") {
    const nextPassword = window.prompt("Choose a new password to finish signing in.");
    if (!nextPassword) throw new Error("A new password is required.");
    return cognitoLogin(username, password, nextPassword, data.Session);
  }
  return data.AuthenticationResult?.AccessToken;
}

function decodeJwtClaims(token) {
  try {
    const part = token.split(".")[1].replace(/-/g, "+").replace(/_/g, "/");
    const binary = atob(part + "=".repeat((4 - part.length % 4) % 4));
    const bytes = Uint8Array.from(binary, c => c.charCodeAt(0));
    return JSON.parse(new TextDecoder().decode(bytes));
  } catch (_) { return {}; }
}

function renderLogin() {
  const panel = el("section", undefined, "panel stack"); panel.append(el("h1", "Staff login"), el("p", `Authentication mode: ${config.mode}`));
  const form = document.createElement("form"); form.className = "stack";
  const username = inputField("Username", "username"); const password = inputField("Password", "password", "password");
  form.noValidate = true;
  username.input.id = "login-username"; password.input.id = "login-password";
  const usernameError = el("span", "", "error"); usernameError.id = "login-username-error";
  const passwordError = el("span", "", "error"); passwordError.id = "login-password-error";
  username.input.setAttribute("aria-describedby", usernameError.id); password.input.setAttribute("aria-describedby", passwordError.id);
  username.label.append(usernameError); password.label.append(passwordError);
  const validateUsername = () => {
    const invalid = !username.input.value.trim();
    usernameError.textContent = invalid ? "Enter your username." : "";
    if (invalid) username.input.setAttribute("aria-invalid", "true"); else username.input.removeAttribute("aria-invalid");
    return !invalid;
  };
  const validatePassword = () => {
    const invalid = !password.input.value;
    passwordError.textContent = invalid ? "Enter your password." : "";
    if (invalid) password.input.setAttribute("aria-invalid", "true"); else password.input.removeAttribute("aria-invalid");
    return !invalid;
  };
  username.input.addEventListener("input", () => { if (username.input.getAttribute("aria-invalid") === "true") validateUsername(); });
  password.input.addEventListener("input", () => { if (password.input.getAttribute("aria-invalid") === "true") validatePassword(); });
  form.append(username.label, password.label);
  const submit = button("Sign in"); submit.type = "submit"; form.append(submit);
  const message = el("p", "", "message"); form.append(message); panel.append(form); app.replaceChildren(panel);
  form.addEventListener("submit", async event => {
    event.preventDefault();
    const usernameValid = validateUsername(); const passwordValid = validatePassword();
    if (!usernameValid || !passwordValid) { (usernameValid ? password.input : username.input).focus(); return; }
    submit.disabled = true; message.className = "message"; message.textContent = "Signing in…";
    try {
      let token; let claims;
      if (config.mode === "local") {
        const result = await api("/local/login", jsonOptions("POST", { username: username.input.value, password: password.input.value }));
        if (result.status !== 200) throw new Error(result.data.message || "Sign-in failed");
        token = result.data.token; claims = { username: result.data.username, "cognito:groups": result.data.groups };
      } else {
        token = await cognitoLogin(username.input.value, password.input.value);
        if (!token) throw new Error("Cognito did not return an access token.");
        claims = decodeJwtClaims(token);
      }
      const user = { username: claims.username || claims["cognito:username"] || username.input.value, groups: groupsFrom(claims["cognito:groups"]) };
      saveSession(token, user); location.hash = user.groups.includes("Organizer") ? "#/dashboard" : "#/scan";
    } catch (error) { message.textContent = error.message; message.className = "message error"; }
    finally { submit.disabled = false; }
  });
}

function showResult(kind, data, originalInput = null) {
  state.currentInput = originalInput;
  overlay.hidden = false; overlay.className = `result-overlay ${kind}`;
  document.querySelector("#result-label").textContent = ({ success: "Admitted", duplicate: "FLAGGED · Already checked in", invalid: "Not admitted", queued: "Queued offline" })[kind];
  document.querySelector("#result-name").textContent = data.attendee?.name || data.name || (kind === "invalid" ? "Pass not verified" : "");
  document.querySelector("#result-reg").textContent = data.attendee?.reg_id || data.reg_id || "";
  document.querySelector("#result-gate").textContent = data.gate ? `Gate: ${data.gate}` : "";
  document.querySelector("#result-time").textContent = data.checked_in_at ? `Original check-in: ${data.checked_in_at}` : data.message || "";
  const override = document.querySelector("#result-override");
  override.hidden = kind !== "duplicate" || !state.user?.groups.includes("Organizer");
  clearTimeout(state.clearTimer); state.clearTimer = setTimeout(() => { overlay.hidden = true; }, 3000);
}

document.querySelector("#result-dismiss").addEventListener("click", () => { overlay.hidden = true; });
overlay.addEventListener("click", event => { if (event.target === overlay) overlay.hidden = true; });
document.querySelector("#result-override").addEventListener("click", async event => {
  event.stopPropagation();
  const input = state.currentInput; const resultReg = document.querySelector("#result-reg").textContent;
  const reason = window.prompt("Why should this check-in be overridden?");
  if (!reason || reason.trim().length < 5 || reason.trim().length > 200) return;
  try {
    const result = await api("/api/override", jsonOptions("POST", { reg_id: resultReg, gate: input?.gate || "Main", reason: reason.trim(), request_id: crypto.randomUUID() }));
    if (result.status === 200) showResult("success", result.data, input);
  } catch (_) {  }
});

function decodeUntrustedToken(token) {
  try {
    const segment = token.split(".")[0].replace(/-/g, "+").replace(/_/g, "/");
    const binary = atob(segment + "=".repeat((4 - segment.length % 4) % 4));
    const bytes = Uint8Array.from(binary, c => c.charCodeAt(0));
    return JSON.parse(new TextDecoder().decode(bytes));
  } catch (_) { return null; }
}

async function offlineCheck(input) {
  const people = await getRoster(); const queued = await getQueue();
  let person;
  if (input.token) {
    const payload = decodeUntrustedToken(input.token);
    if (!payload || !Number.isFinite(Number(payload.exp)) || Number(payload.exp) * 1000 <= Date.now()) {
      showResult("invalid", { message: "QR token is malformed or expired" }, input); return;
    }
    person = people.find(row => row.attendee_id === payload.a);
  } else person = people.find(row => row.reg_id === input.reg_id);
  if (!person) { showResult("invalid", { message: "Attendee is not on this device's cached roster" }, input); return; }
  const queuedAlready = queued.some(item => item.attendee_id === person.attendee_id || item.reg_id === person.reg_id);
  if (person.checked_in || queuedAlready) {
    showResult("duplicate", { name: person.name, reg_id: person.reg_id, message: "Already checked in on the roster or this device" }, input); return;
  }
  const queuedItem = { request_id: input.request_id, token: input.token, reg_id: input.reg_id, gate: input.gate, scanned_at: input.scanned_at, offline: true, attendee_id: person.attendee_id, name: person.name };
  if (!queuedItem.token) delete queuedItem.token;
  if (!queuedItem.reg_id) delete queuedItem.reg_id;
  await putStore("queue", queuedItem); await refreshQueueCount();
  showResult("queued", { name: person.name, reg_id: person.reg_id, gate: input.gate, message: "Provisional entry: will be verified when online" }, input);
}

async function submitScan(value, type) {
  const gate = document.querySelector("#gate-select")?.value || "Main";
  const input = { request_id: crypto.randomUUID(), gate, scanned_at: new Date().toISOString(), offline: false };
  if (type === "token") input.token = value.trim(); else input.reg_id = value.trim();
  state.currentInput = input;
  if (isOffline()) { await offlineCheck(input); return; }
  try {
    const result = await api("/api/checkin", jsonOptions("POST", input));
    if (result.status === 200 && ["success", "duplicate"].includes(result.data.result)) showResult(result.data.result, result.data, input);
    else showResult("invalid", { message: result.data.message || "Scan could not be checked" }, input);
  } catch (_) {
    state.networkOffline = true; updateConnection(); await offlineCheck(input);
  }
}

function stopCamera() {
  clearTimeout(state.scanTimer); state.scanTimer = 0;
  const stream = state.camera; state.camera = null; state.detector = null;
  if (stream) for (const track of stream.getTracks()) track.stop();
}

async function tokenFound(raw, message) {
  if (typeof raw !== "string" || !raw) return;
  const now = Date.now();
  if (raw === state.lastScan && now - state.lastScanAt < 3000) return;
  state.lastScan = raw; state.lastScanAt = now;
  await submitScan(raw, "token");
  if (state.camera) message.textContent = "Camera ready. Point it at a QR pass.";
}

async function startCamera(video, message) {
  if (state.camera) stopCamera();
  if (!window.isSecureContext) { message.textContent = "Camera access requires a secure context. Open this page over HTTPS or on localhost, then allow camera access."; return; }
  if (!navigator.mediaDevices?.getUserMedia) { message.textContent = "Camera access is unavailable in this browser. Use the manual registration ID or token field below."; return; }
  const canvas = document.createElement("canvas");
  const context = canvas.getContext("2d", { willReadFrequently: true });
  if (!context) { message.textContent = "Camera frame decoding is unavailable. Use the manual registration ID or token field below."; return; }
  state.detector = null;
  if (typeof window.BarcodeDetector === "function") {
    try { state.detector = new window.BarcodeDetector({ formats: ["qr_code"] }); }
    catch (_) { state.detector = null; }
  }
  if (!state.detector && typeof window.jsQR !== "function") {
    message.textContent = "QR decoding is unavailable because the bundled fallback did not load. Use the manual registration ID or token field below.";
    return;
  }
  try {
    state.camera = await navigator.mediaDevices.getUserMedia({ video: { facingMode: "environment" }, audio: false });
    const stream = state.camera;
    for (const track of stream.getTracks()) track.addEventListener("ended", () => {
      if (state.camera === stream) {
        stopCamera(); message.textContent = "Camera stopped. Start it again or use manual entry.";
      }
    }, { once: true });
    video.srcObject = stream; await video.play();
    message.textContent = state.detector ? "Camera ready. Point it at a QR pass." : "Camera ready. Using the bundled QR fallback.";
    const frame = async () => {
      if (!state.camera) return;
      if (video.readyState < 2 || !video.videoWidth || !video.videoHeight) {
        state.scanTimer = setTimeout(frame, 200); return;
      }
      try {
        let raw = null;
        if (state.detector) {
          try {
            const codes = await state.detector.detect(video);
            if (codes.length) raw = codes[0].rawValue;
          } catch (_) {
            state.detector = null;
            message.textContent = "Built-in QR detection failed; switching to the bundled fallback.";
          }
        }
        if (!state.detector) {
          const scale = Math.min(1, 640 / video.videoWidth);
          canvas.width = Math.round(video.videoWidth * scale);
          canvas.height = Math.round(video.videoHeight * scale);
          context.drawImage(video, 0, 0, canvas.width, canvas.height);
          const imageData = context.getImageData(0, 0, canvas.width, canvas.height);
          const code = window.jsQR(imageData.data, canvas.width, canvas.height, { inversionAttempts: "dontInvert" });
          if (code) raw = code.data;
        }
        if (raw) await tokenFound(raw, message);
      } catch (_) {
        message.textContent = "QR frame decoding failed. Use the manual registration ID or token field below.";
      }
      if (state.camera) state.scanTimer = setTimeout(frame, 200);
    };
    state.scanTimer = setTimeout(frame, 0);
  } catch (error) {
    stopCamera();
    if (error.name === "NotAllowedError" || error.name === "PermissionDeniedError") message.textContent = "Camera permission was denied. Allow camera access in browser settings or use manual entry.";
    else if (error.name === "NotFoundError" || error.name === "DevicesNotFoundError" || error.name === "OverconstrainedError") message.textContent = "No camera was found for this device. Use manual registration-ID or token entry.";
    else if (error.name === "SecurityError") message.textContent = "Camera access requires HTTPS or localhost. Open a secure URL, then allow camera access.";
    else message.textContent = "Camera could not start. Check camera permission and use manual entry if needed.";
  }
}

function renderScan() {
  if (!state.user) { location.hash = "#/login"; return; }
  const panel = el("section", undefined, "panel stack"); panel.append(el("h1", "Scanner"), el("p", `Signed in as ${state.user.username} · ${state.user.groups.join(", ")}`, "muted"));
  const status = el("span", "", "pill"); status.id = "connection-status"; panel.append(status);
  const rosterStatus = el("p", "Loading roster…", "muted small"); rosterStatus.id = "roster-status"; panel.append(rosterStatus);
  const gateField = el("label", undefined, "field"); gateField.append(el("span", "Gate"));
  const gate = document.createElement("select"); gate.id = "gate-select";
  for (const value of ["Main", "North", "South", "East", "West"]) { const option = el("option", value); option.value = value; gate.append(option); }
  try { gate.value = localStorage.getItem("veriq-gate") || "Main"; } catch (_) {  }
  gate.addEventListener("change", () => { try { localStorage.setItem("veriq-gate", gate.value); } catch (_) {  } });
  gateField.append(gate); panel.append(gateField);
  const videoWrap = el("div", undefined, "video-wrap"); const video = document.createElement("video"); video.setAttribute("playsinline", ""); video.setAttribute("aria-label", "QR camera preview"); videoWrap.append(video); panel.append(videoWrap);
  const cameraMessage = el("p", "Camera is stopped until you choose Start camera.", "message"); panel.append(cameraMessage);
  const cameraControls = el("div", undefined, "button-row"); const start = button("Start camera"); const stop = button("Stop camera", "button secondary");
  start.addEventListener("click", () => startCamera(video, cameraMessage));
  stop.addEventListener("click", () => { stopCamera(); video.srcObject = null; cameraMessage.textContent = "Camera stopped."; });
  cameraControls.append(start, stop); panel.append(cameraControls);
  panel.append(el("h2", "Manual entry"), el("p", "Manual entry is available on every device and browser."));
  const regForm = document.createElement("form"); regForm.className = "button-row";
  const reg = inputField("Registration ID", "reg_id"); reg.input.placeholder = "EVT-0001"; regForm.append(reg.label);
  const regButton = button("Check in ID"); regButton.type = "submit"; regForm.append(regButton);
  regForm.addEventListener("submit", event => { event.preventDefault(); if (reg.input.value.trim()) submitScan(reg.input.value, "reg_id"); }); panel.append(regForm);
  const tokenForm = document.createElement("form"); tokenForm.className = "button-row";
  const token = inputField("Paste QR token (camera fallback)", "qr_token"); token.input.autocomplete = "off"; tokenForm.append(token.label);
  const tokenButton = button("Check in token", "button secondary"); tokenButton.type = "submit"; tokenForm.append(tokenButton);
  tokenForm.addEventListener("submit", event => { event.preventDefault(); if (token.input.value.trim()) submitScan(token.input.value, "token"); }); panel.append(tokenForm);
  const report = el("section", undefined, "card"); report.id = "sync-report"; if (!state.syncReport) report.append(el("p", "Sync report will appear after queued scans sync.", "muted")); panel.append(report);
  if (config.mode === "local") {
    const debug = el("details", undefined, "debug"); debug.append(el("summary", "Local debug controls"));
    const offlineLabel = el("label", undefined, "field"); const offline = document.createElement("input"); offline.type = "checkbox"; offline.checked = state.simulatedOffline;
    offline.addEventListener("change", async () => { state.simulatedOffline = offline.checked; updateConnection(); if (!isOffline()) await flushQueue(); });
    offlineLabel.append(offline, el("span", "Simulate offline")); debug.append(offlineLabel);
    const chaos = document.createElement("input"); chaos.type = "checkbox"; chaos.setAttribute("aria-label", "Simulate notification failure");
    chaos.addEventListener("change", async () => { await api("/local/chaos", jsonOptions("POST", { notify_fail_rate: chaos.checked ? 1 : 0 })); });
    const chaosLabel = el("label", undefined, "field"); chaosLabel.append(chaos, el("span", "Simulate notification failure")); debug.append(chaosLabel); panel.append(debug);
  }
  app.replaceChildren(panel); updateConnection(); if (state.syncReport) renderSyncReport();
  void refreshRoster(true); void refreshQueueCount(); void flushQueue();
  state.timers.push(setInterval(() => refreshRoster(true), 5 * 60 * 1000));
  state.timers.push(setInterval(() => flushQueue(), 10 * 1000));
}

function renderDashboard() {
  if (!state.user?.groups.includes("Organizer")) { location.hash = state.user ? "#/scan" : "#/login"; return; }
  const panel = el("section", undefined, "panel stack"); panel.append(el("h1", "Organizer dashboard"), el("p", `Signed in as ${state.user.username} · ${state.user.groups.join(", ")}`, "muted"));
  const counts = el("div", undefined, "grid"); counts.id = "stats-cards"; panel.append(counts);
  const gates = el("section", undefined, "card"); gates.id = "gate-counts"; panel.append(el("h2", "Counts by gate"), gates);
  const audit = el("section", undefined, "card stack"); audit.id = "audit-feed"; panel.append(el("h2", "Recent audit"), audit);
  if (config.mode === "local") {
    const local = el("section", undefined, "card stack"); local.id = "local-dlq"; local.append(el("h2", "Notification dead-letter list")); panel.append(local);
    state.timers.push(setInterval(() => refreshDashboardLocal(local), 2000));
    const chaosLabel = el("label", undefined, "field"); const chaos = document.createElement("input"); chaos.type = "checkbox";
    chaos.addEventListener("change", async () => { await api("/local/chaos", jsonOptions("POST", { notify_fail_rate: chaos.checked ? 1 : 0 })); });
    chaosLabel.append(chaos, el("span", "Simulate notification failure")); panel.append(chaosLabel);
  }
  app.replaceChildren(panel);
  const refresh = async () => {
    const statsResult = await api("/api/stats");
    if (statsResult.status === 200) {
      counts.replaceChildren();
      for (const [label, value] of [["Registered", statsResult.data.registered], ["Checked in", statsResult.data.checked_in], ["Remaining", statsResult.data.remaining], ["Flagged", statsResult.data.flagged]]) {
        const card = el("div", undefined, "card"); card.append(el("p", label, "muted"), el("h2", value)); counts.append(card);
      }
      gates.replaceChildren();
      for (const [name, value] of Object.entries(statsResult.data.by_gate)) gates.append(el("p", `${name}: ${value}`));
    }
    const auditResult = await api("/api/audit?limit=20");
    if (auditResult.status === 200) {
      audit.replaceChildren();
      for (const item of auditResult.data.items) {
        const row = el("article", undefined, "audit-item");
        row.append(el("strong", `${item.action} · ${item.result}`), el("p", `${item.name} (${item.reg_id}) · ${item.gate} · ${item.actor}`), el("p", item.detail?.reason || ""), el("time", item.ts)); audit.append(row);
      }
    }
  };
  void refresh(); state.timers.push(setInterval(refresh, 2000));
}

async function refreshDashboardLocal(panel) {
  const result = await api("/local/dlq");
  if (result.status !== 200) return;
  panel.replaceChildren(el("h2", "Notification dead-letter list"));
  if (!result.data.items.length) panel.append(el("p", "No failed notification records.", "muted"));
  for (const item of result.data.items) {
    const image = item.dynamodb?.NewImage || {};
    panel.append(el("p", `${image.reg_id?.S || "unknown"} · ${image.name?.S || "Attendee"} · ${image.action?.S || "notification"}`));
  }
}

function render() {
  clearViewResources();
  const route = location.hash || "#/register";
  const navRoute = ["#/register", "#/login", "#/scan", "#/dashboard"].find(path => route.startsWith(path)) || "#/register";
  document.querySelectorAll(".topbar nav a").forEach(link => {
    if (link.getAttribute("href") === navRoute) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  });
  if (route.startsWith("#/register")) renderRegister();
  else if (route.startsWith("#/login")) renderLogin();
  else if (route.startsWith("#/scan")) renderScan();
  else if (route.startsWith("#/dashboard")) renderDashboard();
  else renderRegister();
}

restoreSession();
window.addEventListener("hashchange", render);
window.addEventListener("online", () => { state.networkOffline = false; updateConnection(); void refreshRoster(true); void flushQueue(); });
window.addEventListener("offline", updateConnection);
window.addEventListener("storage", event => { if (event.key === "veriq-queue") void refreshQueueCount(); });
render();
