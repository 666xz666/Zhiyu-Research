// 页面只使用服务端返回的编号。文献文本和用户输入统一作为纯文本渲染。
const $ = (selector) => document.querySelector(selector);
const results = $("#results"),
  input = $("input"),
  modal = $("dialog");
const tabs = {
  papers: ["论文库", "按主题、概念或研究问题检索论文"],
  images: ["图片库", "描述画面，例如「草地上的长颈鹿」"],
  agent: ["任务助手", "先查论文 Transformer，然后总结第一篇"],
};
let items = [],
  tab = "papers",
  revision = 0,
  current,
  page;
function node(tag, value) {
  const el = document.createElement(tag);
  if (value) el.textContent = value;
  return el;
}
async function api(url, body) {
  const response = await fetch(
    "/api/" + url,
    body
      ? {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(body),
        }
      : {},
  );
  if (!response.ok)
    throw Error(
      (await response.json().catch(() => null))?.detail ||
        "请求失败，请刷新资料库",
    );
  return response.json();
}
function card(item) {
  const button = node("button"),
    info = node("div"),
    img = node("img");
  button.className = "card";
  img.loading = "lazy";
  img.alt = "";
  img.src = "/api/preview/" + item.id + "?small=true";
  info.append(
    node("em", item.name + (item.page ? " · 第 " + item.page + " 页" : "")),
  );
  if (!item.images)
    info.append(
      node("h3", item.title),
      node("p", item.excerpt || item.abstract || item.authors),
    );
  button.append(img, info);
  button.onclick = () => {
    current = item;
    modal.showModal();
    showPage(item.page || 1);
  };
  return button;
}
async function showPage(n) {
  page = n;
  const file = current;
  $("#prev").disabled = $("#next").disabled = true;
  $("dialog b").textContent = file.name;
  $("footer span").textContent = "加载中…";
  $("#full").removeAttribute("src");
  const url = "/api/preview/" + file.id + "?page=" + n;
  try {
    const response = await fetch(url);
    if (!response.ok) throw Error();
    const blob = await response.blob();
    if (current !== file || page !== n) return;
    const total = Number(response.headers.get("X-Pages"));
    const local = URL.createObjectURL(blob);
    $("#full").onload = () => URL.revokeObjectURL(local);
    $("#full").src = local;
    $("#prev").disabled = n <= 1;
    $("#next").disabled = n >= total;
    $("footer span").textContent = n + " / " + total;
  } catch {
    $("footer span").textContent = "预览失败，请刷新资料库";
  }
}
$("#prev").onclick = () => showPage(page - 1);
$("#next").onclick = () => showPage(page + 1);
$("#close").onclick = () => modal.close();

// 版本号仅用于丢弃切换视图前尚未完成的旧请求。
async function render(query = "", refresh = false) {
  const id = ++revision;
  const agent = tab === "agent",
    images = tab === "images";
  $("h1").textContent = tabs[tab][0];
  input.placeholder = tabs[tab][1];
  $("#go").textContent = agent ? "执行" : "搜索";
  $("h2").textContent = "正在处理…";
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
        $("h2").textContent = "示例任务";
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
      $("h2").textContent = "已完成 " + steps.length + " 步";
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
    $("h2").textContent =
      (query ? "检索结果" : images ? "全部图片" : "全部论文") +
      " · " +
      rows.length;
    results.append(...rows.map(card));
    if (!rows.length)
      results.append(node("p", "暂无资料，请先通过命令行导入并刷新。"));
  } catch (e) {
    if (id === revision) $("h2").textContent = e.message;
  }
}
for (const button of document.querySelectorAll("nav button"))
  button.onclick = () => {
    $("nav .on").classList.remove("on");
    button.classList.add("on");
    tab = button.dataset.tab;
    input.value = "";
    render();
  };
$("form").onsubmit = (e) => {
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
