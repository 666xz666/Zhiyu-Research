import { $, api, node } from "./ui.js";

// 每个浏览器会话持有随机编号，历史记录由本机后端按提供方隔离。
export function conversation(preview) {
  const panel = $("#chat"),
    thread = $("#thread"),
    model = $("#model"),
    question = $("#question"),
    consent = $("#consent");
  const session = localStorage.getItem("conversation") || crypto.randomUUID();
  localStorage.setItem("conversation", session);
  const context = () => ({ session, provider: model.value || null });
  let revision = 0;
  function busy(value) {
    for (const el of [model, $("#send"), $("#clear"), question, consent])
      el.disabled = value;
  }
  function message(text, user = false) {
    const row = node("article", text);
    if (user) row.className = "user";
    thread.append(row);
    return row;
  }
  async function history() {
    const id = ++revision;
    $("#permission").hidden = !model.value;
    consent.required = Boolean(model.value);
    consent.checked = false;
    thread.replaceChildren();
    busy(true);
    try {
      const rows = await api("history", context());
      if (id !== revision) return;
      if (!rows.length)
        message("可以从一个研究问题开始。回答将附上论文原文和页码。");
      for (const turn of rows) {
        message(turn.question, true);
        message(turn.answer);
      }
    } catch (e) {
      message(e.message);
    } finally {
      if (id === revision) busy(false);
    }
  }
  model.onchange = history;
  $("#clear").onclick = async () => {
    if (!confirm("清除当前会话所有模型的本地历史？")) return;
    busy(true);
    try {
      await api("clear", context());
      await history();
    } catch (e) {
      message(e.message);
    } finally {
      busy(false);
    }
  };
  $("#ask").onsubmit = async (e) => {
    e.preventDefault();
    const text = question.value.trim();
    if (!text || question.disabled) return;
    if (model.value && !consent.checked) {
      consent.reportValidity();
      return;
    }
    busy(true);
    message(text, true);
    const response = message("正在检索论文…");
    response.scrollIntoView({ block: "nearest" });
    try {
      const claims = await api("chat", {
        ...context(),
        text,
        consent: consent.checked,
      });
      question.value = "";
      response.textContent = claims.length
        ? ""
        : "未找到足够的证据，请补充问题或导入论文。";
      for (const c of claims) {
        if (c.text) response.append(node("p", c.text));
        response.append(node("blockquote", c.quote));
        const link = node("button", c.name + " · 第 " + c.page + " 页 ↗");
        link.disabled = !c.id;
        link.onclick = () => preview(c);
        response.append(link);
      }
    } catch (e) {
      response.textContent = e.message;
    } finally {
      busy(false);
      question.focus({ preventScroll: true });
      response.scrollIntoView({ block: "nearest" });
    }
  };
  history();
  return (active) => {
    panel.hidden = !active;
  };
}
