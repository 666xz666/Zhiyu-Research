import { desktop } from "./desktop.js";
import { apiRoot, $, node, api, appearance } from "./ui.js";
import { imports, moves } from "./files.js";
import { workbench } from "./tasks.js";
import { conversation } from "./chat.js";
appearance();
const results = $("#results"),
  input = $("#search input"),
  modal = $("#reader");
const tabs = {
  papers: ["论文库", "按主题、概念或研究问题检索论文"],
  images: ["图片库", "描述画面，例如「草地上的长颈鹿」"],
  chat: ["文献对话", ""],
  agent: ["指令助手", "先查论文 Transformer，然后总结第一篇"],
};
let items = [],
  tab = "papers",
  revision = 0,
  current,
  page;
function preview(item) {
  current = item;
  modal.showModal();
  showPage(item.page || 1);
}
const showChat = conversation(preview);
workbench(
  () => items,
  () => ({ ...current, page }),
  preview,
);
async function refresh() {
  input.value = "";
  await render("", true);
}
imports(refresh);
desktop(refresh);
moves(() => current, refresh);
function card(item) {
  const button = node("button"),
    info = node("div"),
    img = node("img");
  button.className = "card";
  img.loading = "lazy";
  img.alt = "";
  img.src = apiRoot + "preview/" + item.id + "?small=true";
  info.append(
    node("em", item.name + (item.page ? " · 第 " + item.page + " 页" : "")),
  );
  if (!item.images)
    info.append(
      node("h3", item.title),
      node("p", item.excerpt || item.abstract || item.authors),
    );
  button.append(img, info);
  button.onclick = () => preview(item);
  return button;
}
async function showPage(n) {
  page = n;
  $("#similar").disabled = $("#vision").disabled = true;
  const file = current;
  $("#prev").disabled = $("#next").disabled = true;
  $("#reader b").textContent = file.name;
  $("#reader footer span").textContent = "加载中…";
  $("#full").removeAttribute("src");
  const url = apiRoot + "preview/" + file.id + "?page=" + n;
  try {
    const response = await fetch(url);
    if (!response.ok) throw Error();
    const blob = await response.blob();
    if (current !== file || page !== n) return;
    const total = Number(response.headers.get("X-Pages"));
    const local = URL.createObjectURL(blob);
    $("#full").onload = () => URL.revokeObjectURL(local);
    $("#full").src = local;
    $("#similar").disabled = $("#vision").disabled = false;
    $("#prev").disabled = n <= 1;
    $("#next").disabled = n >= total;
    $("#reader footer span").textContent = n + " / " + total;
  } catch {
    $("#reader footer span").textContent = "预览失败，请刷新资料库";
  }
}
$("#prev").onclick = () => showPage(page - 1);
$("#next").onclick = () => showPage(page + 1);
$("#close").onclick = () => modal.close();

// 版本号仅用于丢弃切换视图前尚未完成的旧请求。
async function render(query = "", refresh = false) {
  const id = ++revision;
  const chat = tab === "chat";
  showChat(chat);
  $("#notice").textContent = "";
  $(".hero").hidden = chat;
  $(".tools").hidden = chat;
  $("#paperActions").hidden = tab !== "papers";
  results.hidden = chat;
  if (chat) {
    if (refresh) items = await api("library");
    return;
  }
  const agent = tab === "agent",
    images = tab === "images";
  $("h1").textContent = tabs[tab][0];
  input.placeholder = tabs[tab][1];
  $("#go").textContent = agent ? "执行" : "搜索";
  $(".tools h2").textContent = "正在处理…";
  results.className = images ? "images" : "";
  results.replaceChildren();
  try {
    if (refresh || !items.length) {
      const data = await api("library");
      if (id !== revision) return;
      items = data;
    }
    let rows = items.filter((x) => x.images === images);
    $("#desc").textContent = agent
      ? "本地只读工具 · 检索论文、查找图片、提取摘要"
      : images
        ? "已索引 " + rows.length + " 张图片 · 自然语言搜图"
        : "已索引 " + rows.length + " 篇论文 · 语义与关键词混合检索";
    if (agent) {
      if (!query) {
        $(".tools h2").textContent = "示例任务";
        for (const example of [
          tabs.agent[1],
          "搜图片 雪山；查论文 多模态学习",
        ]) {
          const button = node("button", example);
          button.className = "card";
          button.onclick = () => {
            input.value = example;
            render(example);
          };
          results.append(button);
        }
        return;
      }
      const steps = await api("agent", { text: query });
      if (id !== revision) return;
      $(".tools h2").textContent = "已完成 " + steps.length + " 步";
      steps.forEach((s, i) =>
        results.append(node("article", i + 1 + ". " + s.tool + "\n" + s.text)),
      );
      return;
    }
    if (query) {
      const hits = await api("search", { text: query, images });
      if (id !== revision) return;
      rows = hits.map((hit) => ({
        ...rows.find((row) => row.id === hit.id),
        ...hit,
      }));
    }
    $(".tools h2").textContent =
      (query ? "检索结果" : images ? "全部图片" : "全部论文") +
      " · " +
      rows.length;
    results.append(...rows.map(card));
    if (!rows.length)
      results.append(node("p", "暂无资料，点击右上角导入文件。"));
  } catch (e) {
    if (id === revision) $(".tools h2").textContent = e.message;
  }
}
for (const button of document.querySelectorAll("nav [data-tab]"))
  button.onclick = () => {
    $("nav .on").classList.remove("on");
    button.classList.add("on");
    tab = button.dataset.tab;
    input.value = "";
    render();
  };
$("#search").onsubmit = (e) => {
  e.preventDefault();
  render(input.value.trim());
};
input.onsearch = () => {
  if (!input.value) render();
};
$("#reset").onclick = () => {
  input.value = "";
  render("", true);
};
render();
for (const close of document.querySelectorAll("[data-dismiss]"))
  close.onclick = () => close.closest("dialog").close();
