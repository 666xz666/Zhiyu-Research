import { planner } from "./study.js";
// 任务表单仅选择处理方式，具体模型由后端配置。
import { $ } from "./ui.js";
import { jobCenter } from "./jobs.js";

export function workbench(items, selection, current, preview) {
  const submit = jobCenter(preview);
  const panel = $("#taskForm"),
    engine = $("#engine"),
    prompt = $("#taskPrompt"),
    choices = $("#options");
  const study = planner(items, selection, preview);
  let kind, source;
  function mode() {
    if (kind !== "vision") study.estimate();
    const cloud = Boolean(engine.value),
      vision = kind === "vision";
    $("#allowCloud").hidden = !cloud;
    $("#allowCloud").textContent = vision
      ? "模型服务将收到问题和当前图片或整页 PDF 渲染图，可能计费。"
      : "模型服务会分批接收研究问题和选中论文的原文，每段最多 1000 字符。跨批综合可能重复发送代表片段，按实际调用计费。";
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
    $("#submitTask").reset();
    $("#taskError").textContent = "";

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
        : "综述主题";
    prompt.placeholder = source ? "画面中有什么？" : "例如 视觉注意力机制";
    prompt.value =
      task === "compare"
        ? "研究问题、方法、实验与局限"
        : task === "review"
          ? $("#search input").value
          : "";
    mode();
    panel.showModal();
    study.begin(kind);
  }

  engine.onchange = mode;
  for (const key of ["compare", "review", "vision"])
    $("#" + key).onclick = () => begin(key);
  $("#similar").onclick = async () => {
    if (!$("#matchCount").reportValidity()) return;
    const file = current();
    $("#similar").disabled = true;
    try {
      await submit({
        kind: "similar",
        ids: [file.id],
        page: file.page,
        match_limit: Number($("#matchCount").value),
      });
    } catch (e) {
      $("#reader footer span").textContent = e.message;
    } finally {
      $("#similar").disabled = false;
    }
  };
  $("#submitTask").onsubmit = async (e) => {
    e.preventDefault();
    $("#queue").disabled = true;
    try {
      await submit({
        kind,
        ...(source ? { ids: [source.id] } : study.payload(kind)),
        page: source?.page || 1,
        text: prompt.value.trim(),
        choices: engine.value ? "" : choices.value,
        provider: engine.value || null,
      });
    } catch (error) {
      $("#taskError").textContent = error.message;
    } finally {
      $("#queue").disabled = false;
    }
  };
}
