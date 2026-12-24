import { $, api, node } from "./ui.js";

// 任务只由服务端签发的版本号推进。暂停仅停止请求下一步，不中断已发出的调用。
export function research({ context, busy, message, reply, evidence, list }) {
  const panel = $("#research"),
    mode = $("#depthMode"),
    send = $("#send");
  let state = {},
    pause = false,
    running = false;
  function hint() {
    $("#progress").textContent = mode.value
      ? "只读调研 · 按步调用模型"
      : "移动前需确认";
  }
  mode.onchange = hint;
  function draw() {
    panel.replaceChildren();
    panel.hidden = !state.revision;
    send.disabled = running || !!state.revision;
    mode.disabled = send.disabled;
    if (panel.hidden) return;
    mode.value = String(state.budget);
    hint();
    const bar = node("div");
    bar.className = "bar";
    bar.append(
      node("b", "深度调研 · " + (running ? "执行中" : "待继续")),
      node(
        "small",
        state.used +
          "/" +
          state.budget +
          " 次调用 · " +
          state.evidence +
          " 条资料",
      ),
    );
    const action = (name, fn) => {
      const button = node("button", name);
      button.onclick = fn;
      bar.append(button);
    };
    if (running)
      action(pause ? "等待本步结束…" : "暂停", () => {
        pause = true;
        draw();
      });
    else {
      action("继续调研", () => execute());
      action("结束并保留记录", () => execute(null, true));
    }
    panel.append(bar);
    for (const note of state.notes)
      panel.append(node("p", "✓ " + note.step + " · " + note.finding));
    state.pending.forEach((step, index) =>
      panel.append(node("p", (index ? "○ " : "→ ") + step)),
    );
    if (state.log.length) {
      const details = node("details");
      details.append(
        node("summary", "执行过程 · " + state.log.at(-1)),
        node("p", state.log.join(" → ")),
      );
      panel.append(details);
    }
  }
  // 历史和即时结果复用同一渲染器，刷新后仍能导出并定位原文。
  function render(row) {
    const card = reply(row.answer, row.html);
    if (!row.report) return;
    const save = node("button", "导出调研报告");
    save.onclick = () => {
      const link = node("a");
      link.href = URL.createObjectURL(
        new Blob([row.answer], { type: "text/markdown;charset=utf-8" }),
      );
      link.download = "调研报告.md";
      link.click();
      setTimeout(() => URL.revokeObjectURL(link.href), 1000);
    };
    const trace = node("details");
    const stats = row.report.progress;
    trace.append(
      node("summary", "执行过程 · " + stats.used + " 次调用"),
      node("p", stats.log.join(" → ")),
    );
    card.append(trace, save);
    evidence(card, row.report.items);
  }
  async function restore() {
    state = {};
    if (context().provider) state = await api("research/status", context());
    draw();
  }
  async function execute(text, cancel = false) {
    if (running || !$("#chat").dataset.ready) return;
    pause = false;
    running = true;
    busy(true);
    const scope = context();
    try {
      if (text) {
        state = await api("research/start", {
          ...scope,
          text,
          budget: Number(mode.value),
        });
        $("#welcome")?.remove();
        $("#question").value = "";
        message(text, true);
      }
      draw();
      panel.scrollIntoView({ block: "nearest" });
      while (state.revision && !pause) {
        const result = await api("research/step", {
          ...scope,
          revision: state.revision,
          cancel,
        });
        if (result.done) {
          state = {};
          mode.value = "";
          hint();
          // 重新读取完整记录，避免恢复后遗留占位回答。
          const rows = await api("history", scope);
          $("#thread").replaceChildren();
          for (const row of rows) {
            message(row.question, true);
            render(row);
          }
          break;
        }
        state = result;
        draw();
      }
    } catch (error) {
      message(error.message);
      await restore().catch(() => {});
    } finally {
      await list().catch(() => {});
      running = false;
      busy(false);
      draw();
      (panel.hidden ? $("#thread").lastChild : panel)?.scrollIntoView({
        block: "nearest",
      });
    }
  }
  return { render, restore, execute, draw, pending: () => !!state.revision };
}
