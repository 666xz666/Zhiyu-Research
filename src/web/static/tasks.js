// 任务表单统一处理资料选择和单次外发授权，不复用文献对话的授权。
import { $, node } from "./ui.js";
import { jobCenter } from "./jobs.js";

export function workbench(items, current, preview) {
  const submit = jobCenter(preview);
  const panel = $("#taskForm"),
    engine = $("#engine"),
    prompt = $("#taskPrompt"),
    allow = $("#taskConsent"),
    choices = $("#options");
  const selected = new Set();
  let kind, source;
  function papers() {
    const query = $("#filterPapers").value.toLowerCase();
    const list = $("#paperList");
    list.replaceChildren();
    const update = () => {
      $("#picked").textContent =
        "已选 " + selected.size + " 篇 · 选择 2 至 6 篇论文";
    };
    update();
    for (const item of items()) {
      if (
        item.images ||
        !(item.title + " " + item.name).toLowerCase().includes(query)
      )
        continue;
      const label = node("label"),
        box = node("input");
      box.type = "checkbox";
      box.checked = selected.has(item.id);
      box.onchange = () => {
        if (box.checked && selected.size >= 6) {
          box.checked = false;
          $("#taskError").textContent = "最多选择六篇";
          return;
        }
        if (box.checked) selected.add(item.id);
        else selected.delete(item.id);
        $("#taskError").textContent = "";
        update();
      };
      label.append(box, node("span", item.title + " · " + item.name));
      list.append(label);
    }
    if (!list.children.length) list.append(node("p", "没有匹配的论文。"));
  }
  function mode() {
    const cloud = Boolean(engine.value),
      vision = kind === "vision";
    $("#allowCloud").hidden = !cloud;
    allow.checked = false;
    allow.required = cloud;
    $("#allowCloud span").textContent = vision
      ? " 同意本次向 DeepSeek 发送问题和当前图片或整页 PDF 的渲染图，可能计费。"
      : " 同意本次向 DeepSeek 发送研究问题及最多六段论文原文，每段最多 1000 字符，可能计费。";
    $("#alternatives").hidden = cloud || !vision;
    choices.required = vision && !cloud;
    $("#modeHint").textContent = vision
      ? cloud
        ? "根据图像自由回答问题。"
        : "按图文相似度排列候选答案，分数不代表概率。"
      : cloud
        ? "生成分栏论点并核对原文引用。"
        : "按关键词整理原文摘录，含来源和页码。";
  }
  function begin(task) {
    kind = task;
    source = kind === "vision" ? current() : null;
    selected.clear();
    $("#submitTask").reset();
    $("#taskError").textContent = "";
    $("#papersPick").hidden = task !== "compare";
    if (task === "compare") papers();
    $("#taskTitle").textContent = {
      vision: "图像问答",
      compare: "论文对比",
      review: "自动综述",
    }[task];
    $("#promptLabel").textContent = source
      ? source.name +
        " · 当前画面" +
        (source.name.toLowerCase().endsWith(".pdf")
          ? "（第 " + source.page + " 页）"
          : "")
      : task === "compare"
        ? "对比维度"
        : "综述主题 · 混合检索前五篇论文";
    prompt.placeholder = source ? "画面中有什么？" : "例如 视觉注意力机制";
    prompt.value =
      task === "compare"
        ? "研究问题、方法、实验与局限"
        : task === "review"
          ? $("#search input").value
          : "";
    mode();
    panel.showModal();
  }
  $("#filterPapers").oninput = papers;
  engine.onchange = mode;
  for (const key of ["compare", "review", "vision"])
    $("#" + key).onclick = () => begin(key);
  $("#similar").onclick = async () => {
    const file = current();
    $("#similar").disabled = true;
    try {
      await submit({ kind: "similar", ids: [file.id], page: file.page });
    } catch (e) {
      $("#reader footer span").textContent = e.message;
    } finally {
      $("#similar").disabled = false;
    }
  };
  $("#submitTask").onsubmit = async (e) => {
    e.preventDefault();
    if (kind === "compare" && selected.size < 2) {
      $("#taskError").textContent = "请至少选择两篇论文";
      return;
    }
    $("#queue").disabled = true;
    try {
      await submit({
        kind,
        ids: source ? [source.id] : [...selected],
        page: source?.page || 1,
        text: prompt.value.trim(),
        choices: engine.value ? "" : choices.value,
        provider: engine.value || null,
        consent: allow.checked,
      });
    } catch (error) {
      $("#taskError").textContent = error.message;
    } finally {
      $("#queue").disabled = false;
    }
  };
}
