import { persistMailboxState, restoreMailboxState, upsertMailbox } from "/assets/mailbox_store.js";

const AUTO_REFRESH_MS = 5000;
const MAX_STATUS_LINES = 14;
const state = { mailboxes: [], mailbox: null, messages: [], selectedMessageId: null, timer: null };

const el = {
  localPartInput: document.getElementById("localPartInput"),
  createMailboxBtn: document.getElementById("createMailboxBtn"),
  refreshBtn: document.getElementById("refreshBtn"),
  copyTokenBtn: document.getElementById("copyTokenBtn"),
  autoRefreshCheck: document.getElementById("autoRefreshCheck"),
  mailboxAddress: document.getElementById("mailboxAddress"),
  mailboxId: document.getElementById("mailboxId"),
  mailboxToken: document.getElementById("mailboxToken"),
  mailboxSwitcher: document.getElementById("mailboxSwitcher"),
  messageCount: document.getElementById("messageCount"),
  messageList: document.getElementById("messageList"),
  detailMeta: document.getElementById("detailMeta"),
  detailBody: document.getElementById("detailBody"),
  statusBox: document.getElementById("statusBox"),
};

bootstrap().catch((error) => writeStatus("ERROR", error.message));

async function bootstrap() {
  bindEvents();
  const restored = restoreMailboxState();
  state.mailboxes = restored.mailboxes;
  state.mailbox = restored.mailbox;
  renderMailbox();
  renderMailboxSwitcher();
  renderMessages();
  if (state.mailbox) {
    await refreshMessages();
  }
  updatePolling();
  writeStatus("READY", "前端已加载，等待收件。", true);
}

function bindEvents() {
  el.createMailboxBtn.addEventListener("click", () => handleCreateMailbox().catch(handleError));
  el.refreshBtn.addEventListener("click", () => refreshMessages().catch(handleError));
  el.copyTokenBtn.addEventListener("click", () => copyMailboxToken().catch(handleError));
  el.autoRefreshCheck.addEventListener("change", updatePolling);
}

async function handleCreateMailbox() {
  const localPart = normalizeLocalPart(el.localPartInput.value);
  const existingMailbox = localPart ? findMailboxByLocalPart(localPart) : null;
  if (existingMailbox) {
    await switchMailbox(existingMailbox.id);
    return;
  }

  const payload = localPart ? { local_part: localPart } : {};
  const mailbox = await requestJson("/api/mailboxes", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });

  state.mailboxes = upsertMailbox(state.mailboxes, mailbox);
  state.mailbox = mailbox;
  state.messages = [];
  state.selectedMessageId = null;
  persistMailboxState(state.mailboxes, state.mailbox);
  renderMailbox();
  renderMailboxSwitcher();
  renderMessages();
  writeStatus("MAILBOX", `新邮箱已创建: ${mailbox.address}`);
  await refreshMessages();
}

async function switchMailbox(mailboxId) {
  const target = state.mailboxes.find((item) => item.id === mailboxId);
  if (!target) {
    throw new Error("未找到要切换的邮箱");
  }

  state.mailbox = target;
  state.messages = [];
  state.selectedMessageId = null;
  persistMailboxState(state.mailboxes, state.mailbox);
  renderMailbox();
  renderMailboxSwitcher();
  renderMessages();
  renderEmptyDetail();
  writeStatus("MAILBOX", `已切换到 ${target.address}`);
  await refreshMessages();
}

async function copyMailboxToken() {
  if (!state.mailbox) {
    throw new Error("尚未创建邮箱，无法复制 Token");
  }

  await navigator.clipboard.writeText(state.mailbox.token);
  writeStatus("COPY", "Token 已复制到剪贴板");
}

async function refreshMessages() {
  if (!state.mailbox) {
    writeStatus("INFO", "请先创建邮箱。", true);
    return;
  }

  const endpoint = `/api/mailboxes/${state.mailbox.id}/messages?limit=50`;
  const messages = await requestJson(endpoint, {
    headers: { "X-Mailbox-Token": state.mailbox.token },
  });

  state.messages = messages;
  if (!messages.some((item) => item.id === state.selectedMessageId)) {
    state.selectedMessageId = messages[0]?.id || null;
  }

  renderMessages();
  if (state.selectedMessageId) {
    await loadMessageDetail(state.selectedMessageId);
  } else {
    renderEmptyDetail();
  }
  writeStatus("SYNC", `同步完成，共 ${messages.length} 封邮件`, true);
}

async function loadMessageDetail(messageId) {
  if (!state.mailbox) {
    throw new Error("未找到邮箱上下文");
  }

  const endpoint = `/api/mailboxes/${state.mailbox.id}/messages/${messageId}`;
  const detail = await requestJson(endpoint, {
    headers: { "X-Mailbox-Token": state.mailbox.token },
  });

  state.selectedMessageId = detail.id;
  renderMessageDetail(detail);
  renderMessages();
}

function renderMailbox() {
  const mailbox = state.mailbox;
  el.mailboxAddress.textContent = mailbox?.address || "-";
  el.mailboxId.textContent = mailbox?.id || "-";
  el.mailboxToken.textContent = mailbox?.token || "-";
}

function renderMailboxSwitcher() {
  el.mailboxSwitcher.innerHTML = "";
  if (!state.mailboxes.length) {
    const empty = document.createElement("p");
    empty.className = "muted";
    empty.textContent = "还没有可切换的邮箱";
    el.mailboxSwitcher.append(empty);
    return;
  }

  for (const mailbox of state.mailboxes) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "mailbox-switch-item";
    if (state.mailbox && mailbox.id === state.mailbox.id) {
      button.classList.add("active");
    }
    button.textContent = mailbox.address;
    button.addEventListener("click", () => switchMailbox(mailbox.id).catch(handleError));
    el.mailboxSwitcher.append(button);
  }
}

function renderMessages() {
  el.messageCount.textContent = `${state.messages.length} 封`;
  el.messageList.innerHTML = "";
  if (!state.messages.length) {
    const empty = document.createElement("p");
    empty.textContent = "暂无邮件，点击刷新或等待自动拉取。";
    el.messageList.append(empty);
    return;
  }

  for (const item of state.messages) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "message-item";
    if (item.id === state.selectedMessageId) {
      button.classList.add("active");
    }

    const subject = item.subject || "(无主题)";
    const createdAt = new Date(item.created_at).toLocaleString();
    button.innerHTML = `<strong>${escapeHtml(subject)}</strong><small>${escapeHtml(item.sender)} · ${createdAt}</small>`;
    button.addEventListener("click", () => loadMessageDetail(item.id).catch(handleError));
    el.messageList.append(button);
  }
}

function normalizeLocalPart(raw) {
  return raw.trim().toLowerCase();
}

function findMailboxByLocalPart(localPart) {
  return state.mailboxes.find((item) => extractLocalPart(item.address) === localPart) || null;
}

function extractLocalPart(address) {
  if (!address || !address.includes("@")) {
    return "";
  }
  return address.split("@", 1)[0].toLowerCase();
}

function renderMessageDetail(detail) {
  const metaLines = [
    `ID: ${detail.id}`,
    `FROM: ${detail.sender}`,
    `TO: ${detail.recipients.join(", ")}`,
    `SUBJECT: ${detail.subject || "(无主题)"}`,
    `TIME: ${new Date(detail.created_at).toLocaleString()}`,
  ];

  el.detailMeta.textContent = metaLines.join("\n");
  el.detailBody.textContent = detail.text_body || detail.html_body || detail.raw_source || "(空内容)";
}

function renderEmptyDetail() {
  el.detailMeta.textContent = "";
  el.detailBody.textContent = "暂无内容";
}

function updatePolling() {
  if (state.timer) {
    window.clearInterval(state.timer);
    state.timer = null;
  }

  if (!el.autoRefreshCheck.checked) {
    writeStatus("POLL", "自动刷新已关闭", true);
    return;
  }

  state.timer = window.setInterval(() => refreshMessages().catch(handleError), AUTO_REFRESH_MS);
  writeStatus("POLL", "自动刷新已开启", true);
}

async function requestJson(url, options = {}) {
  const response = await fetch(url, options);
  const body = await response.text();
  if (!response.ok) {
    throw new Error(`请求失败 ${response.status}: ${parseErrorDetail(body)}`);
  }
  if (!body) {
    return null;
  }

  try {
    return JSON.parse(body);
  } catch (error) {
    throw new Error(`响应不是合法 JSON: ${error.message}`);
  }
}

function parseErrorDetail(body) {
  if (!body) {
    return "无错误消息";
  }

  try {
    const parsed = JSON.parse(body);
    return typeof parsed.detail === "string" ? parsed.detail : body;
  } catch (_) {
    return body;
  }
}

function writeStatus(level, message, replaceLast = false) {
  const line = `[${new Date().toLocaleTimeString()}] ${level}: ${message}`;
  const lines = el.statusBox.textContent ? el.statusBox.textContent.split("\n") : [];

  if (replaceLast && lines.length) {
    lines[lines.length - 1] = line;
  } else {
    lines.push(line);
  }

  while (lines.length > MAX_STATUS_LINES) {
    lines.shift();
  }

  el.statusBox.textContent = lines.join("\n");
  el.statusBox.scrollTop = el.statusBox.scrollHeight;
}

function escapeHtml(text) {
  return text
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");
}

function handleError(error) {
  writeStatus("ERROR", error.message);
}
