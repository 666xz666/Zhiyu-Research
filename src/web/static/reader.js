import { $, node, apiRoot } from "./ui.js";

// 每次打开创建独立阅读会话。释放观察器和工作线程，避免切换文件时错页。
export function reader(browser, preview, position) {
  const modal = $("#reader"),
    pages = $("#pages"),
    raster = $("#raster"),
    panel = $("#pdfView"),
    search = $("#pdfFind"),
    status = $("#findStatus");
  let version = 0,
    loading,
    observer,
    zoom = 1,
    current,
    page,
    total,
    results = [],
    match = -1;
  function close() {
    version++;
    observer?.disconnect();
    loading?.destroy();
    loading = null;
    pages.replaceChildren();
    $("#thumbs").replaceChildren();
    $("#outline").replaceChildren();
  }
  modal.addEventListener("close", close);
  function setPage(n) {
    page = n;
    position(n);
    $("#jump").value = n;
    $("#jump").max = total;
    $("#reader footer span").textContent = "/ " + total;
    $("#prev").disabled = n <= 1;
    $("#next").disabled = n >= total;
  }
  function go(n) {
    if (n < 1 || n > total || !Number.isInteger(n)) return;
    if (panel.hidden) {
      const item = browser.navigation()[n - 1];
      if (item) preview(item);
      return;
    }
    setPage(n);
    pages.scrollTop = pages.children[n - 1].offsetTop;
  }
  function mark() {
    for (const el of pages.querySelectorAll(".textLayer span"))
      el.classList.toggle(
        "found",
        !!search.value &&
          el.textContent.toLowerCase().includes(search.value.toLowerCase()),
      );
  }
  async function pdf(item, start, stamp) {
    const base = apiRoot + "pdfjs/";
    const lib = await import(
      /* @vite-ignore */ base + "legacy/build/pdf.min.mjs"
    );
    if (version !== stamp) return;
    lib.GlobalWorkerOptions.workerSrc =
      base + "legacy/build/pdf.worker.min.mjs";
    const response = await fetch(apiRoot + "pdf/" + item.id, {
      method: "POST",
      headers: { "X-Zhiyu": "workspace" },
    });
    if (!response.ok) throw Error();
    const data = await response.arrayBuffer();
    if (version !== stamp) return;
    loading = lib.getDocument({
      data,
      isEvalSupported: false,
      cMapUrl: base + "cmaps/",
      cMapPacked: true,
      standardFontDataUrl: base + "standard_fonts/",
    });
    const doc = await loading.promise,
      first = await doc.getPage(1);
    if (stamp !== version) return;
    total = doc.numPages;
    panel.hidden = false;
    raster.hidden = true;
    for (const el of [search, $("#findNext"), $("#annotate")])
      el.hidden = false;
    $("#jump").hidden = false;
    const outline = $("#outline");
    outline.append(node("option", "目录"));
    async function menu(entries) {
      for (const entry of entries || []) {
        if (version !== stamp) return;
        const option = node("option", entry.title);
        option.value = String(outline.length);
        outline.append(option);
        option.dest = entry.dest;
        await menu(entry.items);
      }
    }
    doc
      .getOutline()
      .then(menu)
      .catch(() => {});
    outline.onchange = async () => {
      let dest = outline.selectedOptions[0].dest;
      if (typeof dest === "string") dest = await doc.getDestination(dest);
      if (dest) {
        const index =
          typeof dest[0] === "number"
            ? dest[0]
            : await doc.getPageIndex(dest[0]);
        if (version === stamp) go(index + 1);
      }
    };
    const viewport = first.getViewport({ scale: 1 });
    // 仅渲染可见页及相邻页，离开窗口释放高分辨率画布。
    observer = new IntersectionObserver(
      (entries) => {
        for (const entry of entries) {
          const slot = entry.target;
          if (!entry.isIntersecting) {
            slot.replaceChildren();
            continue;
          }
          if (slot.childElementCount) continue;
          const canvas = node("canvas"),
            layer = node("div");
          slot.append(canvas, layer);
          (async () => {
            const source = await doc.getPage(Number(slot.dataset.page));
            if (stamp !== version || !slot.contains(canvas)) return;
            const scale =
              slot.clientWidth / source.getViewport({ scale: 1 }).width;
            const view = source.getViewport({ scale });
            slot.style.aspectRatio = view.width + "/" + view.height;
            const ratio = Math.min(
              2,
              window.devicePixelRatio,
              Math.sqrt(6000000 / (view.width * view.height)),
            );
            canvas.width = view.width * ratio;
            canvas.height = view.height * ratio;
            layer.className = "textLayer";
            layer.style.setProperty("--total-scale-factor", scale);
            await source.render({
              canvasContext: canvas.getContext("2d"),
              viewport: view,
              transform: [ratio, 0, 0, ratio, 0, 0],
            }).promise;
            const text = new lib.TextLayer({
              textContentSource: source.streamTextContent(),
              container: layer,
              viewport: view,
            });
            await text.render();
            mark();
          })().catch(() => {
            if (stamp === version) status.textContent = "部分页面无法解析";
          });
        }
      },
      { root: pages, rootMargin: "350px" },
    );
    for (let i = 1; i <= total; i++) {
      const slot = node("div");
      slot.className = "sheet";
      slot.dataset.page = i;
      slot.style.aspectRatio = viewport.width + "/" + viewport.height;
      pages.append(slot);
      observer.observe(slot);
      const thumb = node("button"),
        image = node("img");
      image.loading = "lazy";
      image.src = apiRoot + "preview/" + item.id + "?small=true&page=" + i;
      thumb.append(image, node("small", String(i)));
      thumb.onclick = () => go(i);
      $("#thumbs").append(thumb);
    }
    pages.onscroll = () => {
      if (version !== stamp) return;
      const center = pages.scrollTop + pages.clientHeight * 0.4;
      const active = [...pages.children].findLast((x) => x.offsetTop <= center);
      if (active) setPage(Number(active.dataset.page));
    };
    go(Math.min(total, start));
    search.oninput = () => {
      results = [];
      match = -1;
      status.textContent = "";
      mark();
    };
    $("#findNext").onclick = async () => {
      const term = search.value.trim().toLowerCase();
      if (!term) return;
      if (match === -1) {
        status.textContent = "查找中…";
        const found = [];
        for (let i = 1; i <= total; i++) {
          const text = await (await doc.getPage(i)).getTextContent();
          if (stamp !== version || term !== search.value.trim().toLowerCase())
            return;
          if (
            text.items
              .map((x) => x.str)
              .join(" ")
              .toLowerCase()
              .includes(term)
          )
            found.push(i);
        }
        results = found;
      }
      if (!results.length) {
        status.textContent = "无匹配";
        return;
      }
      match = (match + 1) % results.length;
      go(results[match]);
      mark();
      status.textContent = match + 1 + " / " + results.length + " 页";
    };
    $("#annotate").onclick = () => {
      const sel = window.getSelection();
      browser.note(
        item,
        page,
        pages.contains(sel.anchorNode) ? sel.toString() : "",
      );
    };
  }
  search.onkeydown = (e) => {
    if (e.key === "Enter") $("#findNext").click();
  };
  function scale(value) {
    zoom = Math.max(0.5, Math.min(3, value));
    $("#fit").textContent = Math.round(zoom * 100) + "%";
    $("#full").style.width = zoom * 100 + "%";
    $("#full").style.height = zoom * 65 + "vh";
    if (!panel.hidden) {
      for (const slot of pages.children) {
        observer.unobserve(slot);
        slot.replaceChildren();
        slot.style.width = zoom * 100 + "%";
        observer.observe(slot);
      }
      go(page);
    }
  }
  $("#zoomIn").onclick = () => scale(zoom + 0.25);
  $("#zoomOut").onclick = () => scale(zoom - 0.25);
  $("#fit").onclick = () => scale(1);
  $("#jump").onchange = () => go(Number($("#jump").value));
  return async (item, start, fallback) => {
    close();
    current = item;
    page = start;
    const stamp = version;
    panel.hidden = true;
    raster.hidden = false;
    search.value = "";
    status.textContent = "";
    match = -1;
    results = [];
    scale(1);
    $("#reader b").textContent = item.name;
    $("#full").removeAttribute("src");
    $("#reader footer span").textContent = "读取中…";
    for (const el of [search, $("#findNext"), $("#annotate"), $("#jump")])
      el.hidden = true;
    for (const el of [$("#prev"), $("#next"), $("#similar"), $("#vision")])
      el.disabled = true;
    const isPDF = item.name.toLowerCase().endsWith(".pdf");
    $("#prev").textContent = isPDF ? "上一页" : "上一张";
    $("#next").textContent = isPDF ? "下一页" : "下一张";
    $("#prev").onclick = () => go(page - 1);
    $("#next").onclick = () => go(page + 1);
    if (isPDF) {
      try {
        await pdf(current, start, stamp);
        if (version === stamp)
          $("#similar").disabled = $("#vision").disabled = false;
        return;
      } catch {
        if (version !== stamp) return;
        panel.hidden = true;
        raster.hidden = false;
        status.textContent = "图像预览模式";
        $("#prev").onclick = () => fallback(--page);
        $("#next").onclick = () => fallback(++page);
      }
    }
    await fallback(start);
    if (version !== stamp) return;
    if (!isPDF) {
      const nav = browser.navigation(),
        index = nav.findIndex((x) => x.id === item.id);
      if (index >= 0) {
        total = nav.length;
        setPage(index + 1);
        position(1);
      }
    }
  };
}
