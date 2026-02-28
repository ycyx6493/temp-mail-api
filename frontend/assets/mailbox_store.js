const MAILBOXES_KEY = "temp_mail_mailboxes_v1";
const ACTIVE_MAILBOX_KEY = "temp_mail_active_mailbox_id_v1";
const LEGACY_KEY = "temp_mail_current_mailbox";

export function restoreMailboxState() {
  const mailboxes = readMailboxList();
  const activeId = localStorage.getItem(ACTIVE_MAILBOX_KEY);
  const mailbox = mailboxes.find((item) => item.id === activeId) || mailboxes[0] || null;
  persistMailboxState(mailboxes, mailbox);
  return { mailboxes, mailbox };
}

export function persistMailboxState(mailboxes, mailbox) {
  localStorage.setItem(MAILBOXES_KEY, JSON.stringify(mailboxes));
  localStorage.removeItem(LEGACY_KEY);

  if (mailbox) {
    localStorage.setItem(ACTIVE_MAILBOX_KEY, mailbox.id);
  } else {
    localStorage.removeItem(ACTIVE_MAILBOX_KEY);
  }
}

export function upsertMailbox(mailboxes, mailbox) {
  const next = mailboxes.filter((item) => item.id !== mailbox.id);
  next.unshift(mailbox);
  return next;
}

function readMailboxList() {
  const fromList = parseMailboxList(localStorage.getItem(MAILBOXES_KEY));
  if (fromList.length) {
    return fromList;
  }

  const legacy = parseMailbox(localStorage.getItem(LEGACY_KEY));
  return legacy ? [legacy] : [];
}

function parseMailboxList(raw) {
  if (!raw) {
    return [];
  }

  let parsed = null;
  try {
    parsed = JSON.parse(raw);
  } catch (error) {
    throw new Error(`邮箱列表缓存损坏: ${error.message}`);
  }

  if (!Array.isArray(parsed)) {
    throw new Error("邮箱列表缓存格式错误，必须是数组");
  }

  const result = [];
  const idSet = new Set();
  for (const item of parsed) {
    if (!isValidMailbox(item) || idSet.has(item.id)) {
      continue;
    }
    idSet.add(item.id);
    result.push(item);
  }
  return result;
}

function parseMailbox(raw) {
  if (!raw) {
    return null;
  }

  let parsed = null;
  try {
    parsed = JSON.parse(raw);
  } catch (error) {
    throw new Error(`旧邮箱缓存损坏: ${error.message}`);
  }

  if (!isValidMailbox(parsed)) {
    throw new Error("旧邮箱缓存缺少必要字段(id/token/address)");
  }
  return parsed;
}

function isValidMailbox(item) {
  return !!(item && item.id && item.token && item.address);
}
