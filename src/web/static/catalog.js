import { $, node, api } from "./ui.js";

// 列表只管理视图与选中状态，任务提交使用稳定编号，不依赖当前分页。
export function catalog(card, preview, search) {
  const selected = new Set(),
    root = $("#results"),
    all = $("#choosePage"),
    panel = $("#metadata");
  let original,
    rows = [],
    filtered = [],
    page = 0,
    images = false,
    editing,
    visible = [];
  function update() {
    $("#clearSelection").textContent = "清空选择 · " + selected.size;
    $("#exportList").disabled = $("#clearSelection").disabled = !selected.size;
    all.checked = !!visible.length && visible.every((x) => selected.has(x.id));
    all.indeterminate = !all.checked && visible.some((x) => selected.has(x.id));
  }
  function edit(item) {
    editing = item;
    const form = $("#metadataForm");
    for (const field of form.elements) {
      if (!field.name) continue;
      if (field.type === "checkbox") field.checked = !!item[field.name];
      else
        field.value =
          item[field.name] || (field.name === "reading" ? "未读" : "");
    }
    $("#metaInfo").textContent = [
      item.folder + "/" + item.name,
      item.arxiv && "arXiv " + item.arxiv,
      item.abstract || "暂无摘要",
    ]
      .filter(Boolean)
      .join("\n\n");
    $("#metaError").textContent = "";
    panel.showModal();
  }
  $("#metadataForm").onsubmit = async (e) => {
    e.preventDefault();
    const data = Object.fromEntries(new FormData(e.target));
    data.favorite = e.target.elements.favorite.checked;
    try {
      const saved = await api("annotation/" + editing.id, data);
      Object.assign(editing, saved);
      Object.assign(original.get(editing.id), saved);
      panel.close();
      paint();
    } catch (err) {
      $("#metaError").textContent = err.message;
    }
  };
  function paint() {
    root.replaceChildren();
    const term = $("#catalogFilter").value.trim().toLowerCase();
    const state = $("#readFilter").value;
    filtered = rows.filter(
      (x) =>
        (images ||
          !state ||
          (state === "star" ? x.favorite : (x.reading || "未读") === state)) &&
        (!term ||
          [
            x.name,
            x.folder,
            x.title,
            x.authors,
            x.year,
            x.tags,
            x.doi,
            x.arxiv,
            x.venue,
            x.abstract,
          ]
            .join(" ")
            .toLowerCase()
            .includes(term)),
    );
    const sort = $("#sortBy").value;
    if (sort)
      filtered.sort((a, b) =>
        sort === "year"
          ? (b.year || "").localeCompare(a.year || "")
          : (a[sort] || "").localeCompare(b[sort] || "", "zh"),
      );
    const size = Number($("#pageSize").value),
      pages = Math.max(1, Math.ceil(filtered.length / size));
    page = Math.min(page, pages - 1);
    visible = filtered.slice(page * size, (page + 1) * size);
    $("#pageLabel").textContent =
      page + 1 + " / " + pages + " · " + filtered.length + " 项";
    $("#pageBack").disabled = !page;
    $("#pageForward").disabled = page + 1 >= pages;
    const table = !images && $("#layout").value === "table";
    root.className = images ? "images" : table ? "paperTable" : "";
    for (const item of visible) {
      const box = node("div");
      box.className = "libraryItem";
      const check = node("input");
      check.type = "checkbox";
      check.checked = selected.has(item.id);
      check.setAttribute("aria-label", "选择 " + item.name);
      check.onchange = () => {
        if (check.checked) selected.add(item.id);
        else selected.delete(item.id);
        update();
      };
      let view;
      if (table) {
        view = node("button");
        view.className = "paperRow";
        const main = node("span");
        main.append(
          node("b", (item.favorite ? "★ " : "") + item.title),
          node("small", item.excerpt || item.name),
        );
        view.append(
          main,
          node("span", item.authors || "作者未知"),
          node("span", item.year || "—"),
          node(
            "span",
            item.page ? "第 " + item.page + " 页" : item.reading || "未读",
          ),
        );
        view.onclick = () => preview(item);
      } else view = card(item);
      box.append(check, view);
      if (!images) {
        const detail = node("button", "详情");
        detail.onclick = () => edit(item);
        box.append(detail);
      }
      root.append(box);
    }
    if (!visible.length)
      root.append(
        node(
          "p",
          rows.length || term
            ? "没有符合筛选条件的资料。"
            : "没有可显示的资料，请更换查询或导入文件。",
        ),
      );
    update();
  }
  for (const id of [
    "catalogFilter",
    "readFilter",
    "sortBy",
    "pageSize",
    "layout",
  ])
    $("#" + id).oninput = () => {
      page = 0;
      paint();
    };
  $("#searchMode").onchange = () => {
    if ($("#search input").value.trim()) search();
  };
  all.onchange = () => {
    for (const x of visible)
      if (all.checked) selected.add(x.id);
      else selected.delete(x.id);
    paint();
  };
  $("#clearSelection").onclick = () => {
    selected.clear();
    paint();
  };
  $("#pageBack").onclick = () => {
    page--;
    paint();
  };
  $("#pageForward").onclick = () => {
    page++;
    paint();
  };
  return {
    navigation: () => filtered,
    note(item, page, text) {
      const row = original.get(item.id);
      if (!row) return;
      edit(row);
      const field = $("#metadataForm").elements.notes;
      field.value += (field.value ? "\n" : "") + "第 " + page + " 页 · " + text;
      field.focus();
    },
    selection: () => [...selected],
    show(data, isImages, items) {
      if (images !== isImages) {
        selected.clear();
        $("#catalogFilter").value = "";
        $("#readFilter").value = "";
        $("#sortBy").value = "";
      }
      images = isImages;
      rows = data;
      page = 0;
      const ids = (original = new Map(items.map((x) => [x.id, x])));
      for (const id of selected) if (!ids.has(id)) selected.delete(id);
      $("#exportList").onclick = () => {
        const link = node("a");
        link.href = URL.createObjectURL(
          new Blob(
            [
              JSON.stringify(
                [...selected].map((id) => ids.get(id)),
                null,
                2,
              ),
            ],
            { type: "application/json" },
          ),
        );
        link.download = "资料清单.json";
        link.click();
        setTimeout(() => URL.revokeObjectURL(link.href), 1000);
      };
      for (const el of [$("#readFilter"), $("#layout"), $("#searchMode")])
        el.hidden = images;
      paint();
    },
  };
}
