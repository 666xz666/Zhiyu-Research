// 后台任务只在有未结束任务时轮询，切换资料库不影响任务生命周期。
import { apiRoot, $, node, api } from "./ui.js";
const states = {
  queued: "排队中",
  running: "运行中",
  done: "已完成",
  failed: "失败",
  cancelled: "已取消",
};

function action(title, fn) {
  const button = node("button", title);
  button.onclick = fn;
  return button;
}

// 服务器返回的 Markdown 仅以纯文本展示，下载时保留原始排版。
function report(result, preview) {
  const section = node("div");
  section.className = "report";
  section.append(
    action("下载 Markdown", () => {
      const link = node("a");
      link.href = URL.createObjectURL(
        new Blob([result.markdown], { type: "text/markdown;charset=utf-8" }),
      );
      link.download = "知屿研究报告.md";
      link.click();
      setTimeout(() => URL.revokeObjectURL(link.href), 1000);
    }),
  );
  for (const ref of result.references)
    section.append(
      action(ref.name + " · 第 " + ref.page + " 页 ↗", () => preview(ref)),
    );
  const content = node("div");
  for (const line of result.markdown.split("\n")) {
    if (!line) continue;
    const tag = line.startsWith("# ")
      ? "h3"
      : line.startsWith("## ")
        ? "h4"
        : line.startsWith("> ")
          ? "blockquote"
          : "p";
    content.append(node(tag, line.replace(/^(#{1,2}|>) /, "")));
  }
  section.append(content);
  return section;
}

function matches(rows, preview) {
  const grid = node("div");
  grid.className = "matches";
  if (!rows.length) return node("p", "没有其他可用图片，请先导入图片。");
  for (const item of rows) {
    const button = action("", () => preview(item)),
      image = node("img");
    image.src = apiRoot + "preview/" + item.id + "?small=true";
    image.alt = item.name;
    button.append(
      image,
      node("span", item.name),
      node("em", "相似度 " + item.score),
    );
    grid.append(button);
  }
  return grid;
}

export function jobCenter(preview) {
  const panel = $("#jobs"),
    list = $("#jobList"),
    status = $("#jobMessage");
  const owner = { session: localStorage.getItem("conversation") };
  let timer,
    revision = 0,
    selected = null;
  const active = (j) => ["queued", "running"].includes(j.status);
  async function remove(job) {
    try {
      await api("jobs/remove/" + job.id, owner);
      await sync();
    } catch (e) {
      status.textContent = e.message;
    }
  }
  function entry(job) {
    const row = node("section"),
      bar = node("div"),
      title = node("b", job.title);
    row.className = "job";
    bar.className = "bar";
    bar.append(title, node("em", states[job.status]));
    if (job.status !== "running")
      bar.append(
        action(job.status === "queued" ? "取消" : "移除", () => remove(job)),
      );
    row.append(bar);
    if (job.error) row.append(node("p", job.error));
    if (job.result) {
      const details = node("details");
      details.open = job.id === selected;
      details.append(node("summary", "查看结果"));
      const data = job.result;
      details.append(
        data.markdown
          ? report(data, preview)
          : data.matches
            ? matches(data.matches, preview)
            : node("article", data.answer),
      );
      row.append(details);
    }
    return row;
  }
  async function sync() {
    clearTimeout(timer);
    const version = ++revision;
    try {
      const jobs = await api("jobs/list", owner);
      if (version !== revision) return;
      const count = jobs.filter(active).length;
      $("#jobCount").textContent = count ? " · " + count : "";
      status.textContent = jobs.length
        ? ""
        : "暂无任务。从论文库发起研究报告，或在文件预览中使用视觉工具。";
      // 保持已展开的结果及滚动位置，仅更新状态变化的条目。
      const old = new Map([...list.children].map((el) => [el.dataset.key, el]));
      let i = 0;
      for (const job of jobs) {
        const key = job.id + job.status;
        const row = old.get(key) || entry(job);
        row.dataset.key = key;
        if (list.children[i] !== row)
          list.insertBefore(row, list.children[i] || null);
        old.delete(key);
        i++;
      }
      for (const row of old.values()) row.remove();
      if (count) timer = setTimeout(sync, 1100);
    } catch (e) {
      status.textContent = e.message;
    }
  }
  function open() {
    if (!panel.open) panel.showModal();
    sync();
  }
  $("#jobsOpen").onclick = open;
  $("#checkJobs").onclick = sync;
  sync();
  return async (payload) => {
    const result = await api("jobs/submit", { ...payload, ...owner });
    selected = result.id;
    $("#reader").close();
    $("#taskForm").close();
    open();
    panel.scrollTop = 0;
  };
}
