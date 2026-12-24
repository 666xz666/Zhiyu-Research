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

// 对比单元格只展示有出处的引文，点击定位对应 PDF 页面。
function matrix(rows, preview) {
  const box = node("div"),
    table = node("table"),
    head = node("tr");
  box.className = "matrix";
  const fields = [
    ...new Set(rows.flatMap((r) => r.cells.map((c) => c.section))),
  ];
  for (const title of ["文献", ...fields]) head.append(node("th", title));
  table.append(head);
  for (const row of rows) {
    const line = node("tr");
    line.append(node("th", row.name));
    for (const field of fields) {
      const cell = node("td");
      for (const c of row.cells.filter((c) => c.section === field))
        cell.append(
          action(c.quote + " · 第 " + c.page + " 页 ↗", () =>
            preview({ id: row.id, name: row.name, page: c.page }),
          ),
        );
      if (!cell.children.length) cell.textContent = "未找到证据";
      line.append(cell);
    }
    table.append(line);
  }
  box.append(table);
  return box;
}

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
  section.prepend(
    node(
      "p",
      "引用覆盖 " +
        result.cited +
        " / " +
        result.total +
        " 篇 · " +
        result.batches +
        " 批 · 模型调用 " +
        result.calls +
        " 次" +
        (result.usage?.prompt_tokens
          ? " · 输入 " +
            result.usage.prompt_tokens +
            " / 输出 " +
            (result.usage.completion_tokens ?? "未知") +
            " tokens"
          : ""),
    ),
  );
  if (result.matrix?.length) section.append(matrix(result.matrix, preview));
  const content = node("div");
  content.className = "markdown";
  content.innerHTML = result.html;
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
  let archive = false,
    timer,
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
    bar.append(
      title,
      node(
        "em",
        job.created
          ? new Date(job.created).toLocaleString()
          : states[job.status],
      ),
    );
    if (job.status === "running" && job.progress)
      row.append(node("small", job.progress));
    if (job.request && !active(job))
      bar.append(
        action(job.status === "failed" ? "重试" : "重新生成", async () => {
          if (
            job.request.provider &&
            !confirm("重新提交将再次调用模型服务，可能计费。是否继续？")
          )
            return;
          try {
            await submit(job.request);
          } catch (e) {
            status.textContent = e.message;
          }
        }),
      );
    if (!job.created && (job.status !== "running" || job.progress))
      bar.append(action(active(job) ? "取消" : "移除", () => remove(job)));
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
      const tasks = await api("jobs/list", owner);
      const query = $("#reportQuery").value.trim().toLowerCase();
      const jobs = archive
        ? (await api("jobs/reports", owner)).filter((r) =>
            r.result.markdown.toLowerCase().includes(query),
          )
        : tasks;
      if (version !== revision) return;
      const count = tasks.filter(active).length;
      $("#jobCount").textContent = count ? " · " + count : "";
      status.textContent = jobs.length
        ? ""
        : archive
          ? "暂无匹配的研究报告。"
          : "暂无任务。从论文库发起研究报告，或在文件预览中使用视觉工具。";
      // 保持已展开的结果及滚动位置，仅更新状态变化的条目。
      const old = new Map([...list.children].map((el) => [el.dataset.key, el]));
      let i = 0;
      for (const job of jobs) {
        const key = job.id + job.status + (job.progress || "");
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
  function open(saved = false) {
    archive = saved;
    $("#reportQuery").hidden = !saved;
    $("#jobs h2").textContent = saved ? "报告库" : "任务中心";
    if (!panel.open) panel.showModal();
    sync();
  }
  $("#jobsOpen").onclick = $("#liveJobs").onclick = () => open();
  $("#savedReports").onclick = () => open(true);
  $("#reportQuery").oninput = sync;
  $("#jobs").onclose = () => {
    archive = false;
  };
  $("#checkJobs").onclick = sync;
  sync();
  return submit;
  async function submit(payload) {
    const result = await api("jobs/submit", { ...payload, ...owner });
    selected = result.id;
    $("#reader").close();
    $("#taskForm").close();
    open();
    panel.scrollTop = 0;
  }
}
