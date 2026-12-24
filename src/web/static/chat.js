import { research } from "./research.js";
import { $, api, node } from "./ui.js";

// 会话编号与任务中心的浏览器身份分开，切换对话不会改变任务归属。
export function conversation(preview, refresh) {
  const thread = $("#thread"),
    question = $("#question"),
    progress = $("#progress"),
    stop = $("#stop");
  const session = localStorage.getItem("conversation") || crypto.randomUUID();
  localStorage.setItem("conversation", session);
  let active = null,
    archived = false,
    stopped = false;
  const context = () => ({
    session,
    thread: active,
    provider: archived ? null : "agent",
  });
  const study = research({ context, busy, message, reply, evidence, list });
  function busy(value) {
    for (const el of [
      $("#newThread"),
      $("#clear"),
      question,
      $("#send"),
      $("#depthMode"),
      ...document.querySelectorAll("#threads button"),
    ])
      el.disabled = value;
  }
  function message(text, user = false) {
    const row = node("article", text);
    if (user) row.className = "user";
    thread.append(row);
    return row;
  }
  // 仅插入后端受限 Markdown 渲染器生成的片段，问题、工具输出和路径始终按文本显示。
  function reply(text, html) {
    const row = message("");
    const content = node("div");
    content.className = "markdown";
    if (html) content.innerHTML = html;
    else content.textContent = text;
    row.append(content);
    return row;
  }
  function welcome() {
    const box = node("div");
    box.id = "welcome";
    box.append(
      node("small", "知屿   /   RESEARCH"),
      node("h2", "今天想研究什么？"),
      node("p", "检索资料、对比论文或规划整理任务，移动文件前会请你确认。"),
    );
    for (const text of [
      "对比两篇关于 Transformer 的论文",
      "找出海边日落的图片",
      "按研究主题给出论文整理建议",
    ]) {
      const button = node("button", text + " ↗");
      button.onclick = () => {
        question.value = text;
        question.focus();
      };
      box.append(button);
    }
    thread.replaceChildren(box);
  }
  async function list(latest = false) {
    // 历史离线会话只供回看，禁止作为新模型的上下文。
    const [rows, legacy] = await Promise.all([
      api("threads", { session, provider: "agent" }),
      api("threads", { session, provider: null }),
    ]);
    if (latest)
      active = rows.length
        ? rows[0].thread
        : crypto.randomUUID().replaceAll("-", "");
    $("#threads").replaceChildren();
    for (const row of [
      ...rows,
      ...legacy.map((row) => ({ ...row, archive: true })),
    ]) {
      const b = node("button", (row.archive ? "归档 · " : "") + row.title);
      b.title = row.title;
      b.disabled = question.disabled;
      b.classList.toggle(
        "selected",
        row.thread === active && !!row.archive === archived,
      );
      b.onclick = () => open(row.thread, !!row.archive);
      $("#threads").append(b);
    }
    return rows;
  }
  async function open(id, archive = false) {
    archived = archive;
    $("#ask").hidden = archived;
    $("#archive").hidden = !archived;
    busy(true);
    question.value = "";
    thread.replaceChildren();
    try {
      if (id !== undefined) active = id?.replaceAll("-", "") ?? null;
      await list(id === undefined);
      const rows = await api("history", context());
      if (!rows.length) welcome();
      for (const row of rows) {
        message(row.question, true);
        study.render(row);
      }
      await study.restore();
      if (rows.length) thread.lastChild.scrollIntoView({ block: "nearest" });
    } catch (e) {
      message(e.message);
    } finally {
      busy(false);
      study.draw();
    }
  }
  $("#newThread").onclick = () => open(crypto.randomUUID());
  $("#clear").onclick = async () => {
    if (!confirm("永久删除当前会话及其所有模型的记录？")) return;
    busy(true);
    try {
      await api("clear", context());
      await open();
    } catch (e) {
      message(e.message);
      busy(false);
    }
  };
  function evidence(parent, items) {
    for (const item of items) {
      const link = node(
        "button",
        "[" +
          item.ref +
          "] " +
          item.name +
          (item.page ? " · 第 " + item.page + " 页" : "") +
          " ↗",
      );
      link.onclick = () => preview(item);
      parent.append(link);
      if (item.quote) parent.append(node("blockquote", item.quote));
    }
  }
  // 移动凭证只绑定显式点击，永不回传模型。
  function proposal(plan) {
    const card = message(
      "移动磁盘文件 · 两分钟内有效\n" +
        plan.source +
        "\n→ " +
        plan.target +
        "\n",
    );
    for (const ok of [false, true]) {
      const button = node("button", ok ? "确认移动" : "取消");
      card.append(button);
      button.onclick = async () => {
        card.replaceChildren("处理中…");
        try {
          await api("moves/" + plan.token + "?confirm=" + ok, {});
          card.textContent = ok ? "文件已移动" : "已取消";
          if (ok) await refresh();
        } catch (e) {
          card.textContent = e.message;
        }
      };
    }
  }
  stop.onclick = () => {
    stopped = true;
    stop.disabled = true;
    progress.textContent = "等待当前调用结束…";
  };
  question.onkeydown = (e) => {
    if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
      e.preventDefault();
      $("#ask").requestSubmit();
    }
  };
  $("#ask").onsubmit = async (e) => {
    e.preventDefault();
    const text = question.value.trim();
    if (archived || !text || question.disabled) return;
    if (!$("#chat").dataset.ready) {
      progress.textContent = "资料库尚未就绪，请稍后重试";
      return;
    }
    if (study.pending()) return;
    if ($("#depthMode").value) return study.execute(text);
    $("#welcome")?.remove();
    busy(true);
    question.value = "";
    message(text, true);
    stopped = false;
    stop.hidden = false;
    stop.disabled = false;
    $("#send").hidden = true;
    // 每轮独立分组，更新进度时保留用户手动展开的状态。
    const trace = node("details"),
      caption = node("summary");
    trace.className = "trace";
    trace.append(caption);
    let count = 0;
    let url = "assistant",
      body = { ...context(), text };
    try {
      for (let step = 1; ; step++) {
        progress.textContent = "第 " + step + " 步 · 正在决策";
        const event = await api(url, body);
        if (event.compressed) message("已压缩早期上下文 · 完整历史仍保留");
        if (stopped && event.next) {
          await api("assistant/" + event.next + "?stop=true", {});
          message("已停止");
          break;
        }
        if (event.move) {
          if (stopped) {
            await api("moves/" + event.move.token, {});
            message("已取消");
          } else proposal(event.move);
          break;
        }
        if (event.done) {
          evidence(reply(event.text, event.html), event.items);
          break;
        }
        const details = node("details");
        details.append(
          node(
            "summary",
            (event.detail ? "✓ " : "↻ ") +
              event.label +
              (event.detail
                ? " · " + event.detail + " · " + event.items.length + " 条"
                : ""),
          ),
        );
        evidence(details, event.items);
        if (!count) thread.append(trace);
        trace.append(details);
        count++;
        caption.textContent = "检索过程 · " + count + " 步 · " + event.label;
        if (!trace.open) trace.scrollIntoView({ block: "nearest" });
        url = "assistant/" + event.next;
        body = {};
      }
      await list();
    } catch (err) {
      message(err.message);
      question.value = text;
      await list().catch(() => {});
    } finally {
      if (count) caption.textContent = "检索过程 · " + count + " 步";
      busy(false);
      stop.hidden = true;
      $("#send").hidden = false;
      progress.textContent = "移动前需确认";
      thread.lastChild?.scrollIntoView({ block: "nearest" });
    }
  };
  open();
  return (active) => {
    $("#chat").hidden = !active;
  };
}
