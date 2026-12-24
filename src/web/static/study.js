import { $, api, node } from "./ui.js";

// 候选预览只在本机执行。模型仅接收提交时勾选的文献证据。
export function planner(items, selection, preview) {
  const chosen = new Set(),
    policy = $("#scope"),
    topic = $("#taskPrompt"),
    list = $("#paperList"),
    depth = $("#depth");
  let rows = [],
    revision = 0,
    ready = false;
  let estimateRevision = 0;
  const budget = () => ({
    depth: depth.value,
    window: Number($("#windowSize").value),
    input_rate: $("#inputRate").value ? Number($("#inputRate").value) : null,
    output_rate: $("#outputRate").value ? Number($("#outputRate").value) : null,
  });
  async function estimate() {
    const revision = ++estimateRevision,
      cloud = !!$("#engine").value;
    $("#budgetOptions").hidden = !cloud;
    for (const input of $("#budgetOptions").querySelectorAll("input"))
      input.disabled = !cloud;
    const text =
      "已选 " +
      chosen.size +
      " 篇 · 每篇最多 " +
      depth.selectedOptions[0].dataset.size +
      " 段";
    $("#picked").textContent = text + (cloud ? "" : " · 本地提取");
    if (!cloud || !chosen.size) return;
    try {
      const data = await api("jobs/estimate?size=" + chosen.size, budget());
      if (revision === estimateRevision)
        $("#picked").textContent =
          text +
          " · 预计最多 " +
          data.calls +
          " 次调用" +
          (data.cost === null ? "" : " · 满窗口费用约 " + data.cost.toFixed(3));
    } catch (e) {
      if (revision === estimateRevision) $("#picked").textContent = e.message;
    }
  }
  $("#budgetOptions").oninput = estimate;
  function display() {
    list.replaceChildren();
    const query = $("#filterPapers").value.trim().toLowerCase();
    for (const item of rows) {
      if (
        ![item.title, item.name, item.authors]
          .join(" ")
          .toLowerCase()
          .includes(query)
      )
        continue;
      const line = node("div"),
        label = node("label"),
        box = node("input"),
        info = node("span", item.title),
        view = node("button", item.page ? "第 " + item.page + " 页" : "预览");
      if (item.excerpt) info.append(node("small", item.excerpt.slice(0, 115)));
      line.className = "candidate";
      view.type = "button";
      view.onclick = () => preview(item);
      box.type = "checkbox";
      box.checked = chosen.has(item.id);
      box.onchange = () => {
        if (box.checked) chosen.add(item.id);
        else chosen.delete(item.id);
        estimate();
      };
      label.append(box, info);
      line.append(label, view);
      list.append(line);
    }
    if (!list.children.length) list.append(node("p", "没有符合条件的论文"));
    estimate();
  }
  function reset() {
    revision++;
    estimateRevision++;
    ready = false;
    chosen.clear();
    rows = [];
    list.replaceChildren();
    $("#picked").textContent = "请先预览候选论文";
  }
  function change() {
    reset();
    $("#topCount").disabled = $("#topCount").hidden = policy.value !== "top";
    $("#recommend").hidden = ["manual", "all"].includes(policy.value);
    if ($("#recommend").hidden) {
      rows = items().filter((x) => !x.images);
      const saved = new Set(selection());
      for (const x of rows)
        if (policy.value === "all" || saved.has(x.id)) chosen.add(x.id);
      rows.sort((a, b) => Number(chosen.has(b.id)) - Number(chosen.has(a.id)));
      ready = true;
      display();
    }
  }
  async function suggest() {
    reset();
    const stamp = revision,
      text = topic.value.trim(),
      limit = Number($("#topCount").value);
    if (!text) {
      topic.focus();
      return;
    }
    if (policy.value === "top" && !$("#topCount").reportValidity()) return;
    $("#picked").textContent = "正在本地检索…";
    $("#taskError").textContent = "";
    try {
      const papers = items().filter((x) => !x.images),
        byId = new Map(papers.map((x) => [x.id, x]));
      const auto = policy.value === "auto";
      // 使用两路检索的排名共识，避免把 RRF 分数当成概率。候选不足时保留首项供核对。
      const count = Math.max(1, Math.ceil(Math.sqrt(papers.length)));
      const search = (mode, k) => api("search", { text, mode, limit: k });
      const hits = auto
        ? await search("dense", count)
        : await search($("#searchMode").value, limit);
      const lexical = auto
        ? new Set((await search("bm25", count)).map((x) => x.id))
        : new Set();
      if (stamp !== revision) return;
      const ranked = hits
        .filter((x) => byId.has(x.id))
        .map((h) => ({ ...byId.get(h.id), ...h }));
      const recommended = auto
        ? ranked.filter((x) => lexical.has(x.id))
        : ranked;
      for (const x of recommended.length ? recommended : ranked.slice(0, 1))
        chosen.add(x.id);
      const seen = new Set(ranked.map((x) => x.id));
      rows = [...ranked, ...papers.filter((x) => !seen.has(x.id))];
      rows.sort((a, b) => Number(chosen.has(b.id)) - Number(chosen.has(a.id)));
      ready = true;
      display();
      if (auto && !recommended.length)
        $("#taskError").textContent =
          "两路检索没有共同候选，请核对首项或手动选择。";
    } catch (e) {
      if (stamp === revision) $("#taskError").textContent = e.message;
    }
  }
  policy.onchange = change;
  $("#recommend").onclick = suggest;
  $("#filterPapers").oninput = display;
  depth.onchange = estimate;
  $("#topCount").oninput = reset;
  $("#clearCandidates").onclick = () => {
    chosen.clear();
    display();
  };
  topic.oninput = () => {
    if (!$("#recommend").hidden) reset();
  };
  return {
    estimate,
    begin(kind) {
      reset();
      $("#papersPick").hidden = kind === "vision";
      if (kind === "vision") {
        for (const field of $("#papersPick").querySelectorAll("input,select"))
          field.disabled = true;
        return;
      }
      for (const field of $("#papersPick").querySelectorAll("input,select"))
        field.disabled = false;
      policy.value =
        selection().length || kind === "compare" ? "manual" : "auto";
      change();
      if (policy.value === "auto" && topic.value.trim()) suggest();
    },
    payload(kind) {
      if (!ready) throw Error("请先预览候选论文");
      if (chosen.size < (kind === "compare" ? 2 : 1))
        throw Error(
          kind === "compare" ? "对比至少选择两篇论文" : "请至少选择一篇论文",
        );
      return {
        ids: [...chosen],
        ...($("#engine").value ? budget() : { depth: depth.value }),
      };
    },
  };
}
