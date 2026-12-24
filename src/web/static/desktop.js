// 桌面能力由宿主首页注入。普通浏览器继续使用文件副本导入。
import { $, api, node } from "./ui.js";
const labels = { bge: "论文语义编码", siglip: "图文检索", ranker: "论文精排" };

function button(title, action) {
  const el = node("button", title);
  el.onclick = action;
  return el;
}
function row(title, hint, ...controls) {
  const el = node("div"),
    info = node("div");
  el.className = "settingRow";
  info.append(node("b", title), node("p", hint));
  el.append(info, ...controls);
  return el;
}

export function desktop(refresh) {
  const space = document.documentElement.dataset.space;
  if (!space) return;
  const dialog = $("#settings"),
    error = $("#settingsError"),
    bar = $("#shortProgress");
  $("#desktopBar").hidden = $("#folderImport").hidden = false;
  let polling,
    working = false,
    requesting = false,
    updating = false;
  const request = (action, body = {}) => api("desktop/" + action, body);

  // 维护请求互斥。原生对话框取消时不产生目录授权或索引。
  async function act(fn) {
    if (requesting || working) return;
    requesting = true;
    error.textContent = "";
    disable(true);
    try {
      await fn();
    } catch (e) {
      error.textContent = e.message;
    } finally {
      requesting = false;
      await sync();
    }
  }
  function disable(value) {
    dialog
      .querySelectorAll("section button,section select")
      .forEach((el) => (el.disabled = value));
    $("#folderOpen").disabled = value;
  }
  function page(tab) {
    $("#modelsPanel").hidden = tab !== "models";
    $("#spacesPanel").hidden = tab !== "libraries";
    $("#servicesPanel").hidden = tab !== "services";
    for (const key of ["models", "libraries", "services"])
      $("#" + key + "Tab").classList.toggle("on", key === tab);
  }
  function open(tab) {
    page(tab);
    if (!dialog.open) dialog.showModal();
    error.textContent = "";
    sync();
  }
  function change(action, data) {
    if (!confirm("切换将重新加载界面，未提交的输入会丢失。继续吗？")) return;
    act(async () => {
      await request(action, data);
      location.reload();
    });
  }
  function libraries(state) {
    const library = state.spaces[space];
    $("#spaceName").textContent = library.name;
    $("#spaceList").replaceChildren(
      ...Object.entries(state.spaces).map(([id, entry]) => {
        const active = id === space;
        return row(
          entry.name,
          entry.folders.length + " 个原路径来源",
          active
            ? node("em", "当前库")
            : button("切换", () => change("switch", { space: id })),
        );
      }),
    );
    const folders = $("#folderList");
    folders.replaceChildren(
      ...library.folders.map((path, position) =>
        row(
          path,
          "原路径索引",
          button("重新扫描", () => index({ position })),
        ),
      ),
    );
    if (!library.folders.length) folders.append(node("p", "尚未关联文件夹。"));
  }
  function models(state) {
    $("#mirror").value = state.mirror;
    $("#cachePath").textContent = "受管缓存 · " + state.root;
    $("#modelList").replaceChildren(
      ...state.models.map((model) => {
        const operation = (action) =>
          act(() => request("model", { action, kind: model.kind }));
        const buttons = [];
        if (model.missing.length && !model.external)
          buttons.push(button("下载", () => operation("download")));
        if (!model.missing.length)
          buttons.push(button("校验", () => operation("verify")));
        if (model.external)
          buttons.push(button("切回缓存", () => operation("reset")));
        const size = (model.size / 1048576).toFixed(1) + " MiB";
        const status = model.missing.length
          ? "缺少 " + model.missing.length + " 个文件"
          : model.verified
            ? "校验通过"
            : "待校验";
        const item = row(
          model.title + " · " + labels[model.kind],
          (model.external ? "外部只读" : "本机缓存") +
            " · " +
            size +
            " · " +
            status,
          ...buttons,
        );
        const info = item.firstChild;
        info.append(node("small", model.path));
        if (model.missing.length)
          info.append(node("p", model.missing.join("、")));
        return item;
      }),
    );
  }

  // 面板关闭后保留进度轮询，目录扫描完成再刷新资料库。
  let generation = 0;
  async function sync() {
    const id = ++generation;
    clearTimeout(polling);
    try {
      const state = await api("desktop");
      if (id !== generation) return;
      const status = state.progress;
      const wasBusy = working;
      working = status.busy;
      if (!working || !wasBusy) {
        libraries(state);
        models(state);
      }
      const progress = $("#maintenance progress");
      progress.hidden = !working;
      if (status.total) {
        progress.max = status.total;
        progress.value = status.current;
      } else progress.removeAttribute("value");
      const percent = status.total
        ? " · " + Math.floor((status.current / status.total) * 100) + "%"
        : "";
      $("#operation").textContent = status.message + percent;
      bar.textContent = working ? "处理中" + percent : "";
      if (working) polling = setTimeout(sync, 650);
      else if (updating) {
        updating = false;
        await refresh();
        $("#notice").textContent = status.message;
      }
    } catch (e) {
      error.textContent = e.message;
      bar.textContent = "状态读取失败";
    } finally {
      disable(working || requesting);
    }
  }

  function index(payload) {
    act(async () => {
      await request("index", { space, ...payload });
      updating = true;
    });
  }
  function choose() {
    open("libraries");
    act(async () => {
      $("#operation").textContent = "请选择文件夹…";
      const selection = await request("pick", { space });
      if (!selection) return;
      $("#selectedPath").textContent = selection.path;
      $("#folderStats").textContent =
        selection.papers + " 篇论文 · " + selection.images + " 张图片";
      const confirmBox = $("#indexConfirm");
      $("#startIndex").disabled = !(selection.papers + selection.images);
      $("#startIndex").onclick = () => {
        confirmBox.close();
        index({ ticket: selection.ticket });
      };
      confirmBox.showModal();
    });
  }
  $("#libraryOpen").onclick = () => open("libraries");
  $("#modelsOpen").onclick = () => open("models");
  $("#librariesTab").onclick = () => page("libraries");
  $("#modelsTab").onclick = () => page("models");

  const form = $("#serviceForm"),
    feedback = $("#serviceMessage");
  dialog.addEventListener("close", () => form.reset());
  // 密钥只在提交期间从密码框读取，服务列表不提供密钥回填。
  async function services() {
    const state = await api("desktop/services");
    const list = $("#serviceList");
    list.replaceChildren();
    for (const [id, config] of Object.entries({
      "": { name: "默认服务", address: "使用后端配置" },
      ...state.entries,
    })) {
      const key = id || "default";
      const changeService = async (action) => {
        if (
          action === "activate" &&
          !confirm("切换模型将重新加载页面，未提交的输入会丢失。继续吗？")
        )
          return;
        if (
          action === "delete" &&
          !confirm("移除这项配置及其系统凭据？历史问答将保留。")
        )
          return;
        feedback.textContent = "处理中…";
        try {
          await request("services/" + action + "/" + key);
          if (action === "activate") location.reload();
          else if (action === "test")
            feedback.textContent = "文本模型连接成功，JSON 返回格式正确。";
          else {
            feedback.textContent = "已移除配置";
            await services();
          }
        } catch (e) {
          feedback.textContent = e.message;
        }
      };
      const controls = [button("测试连接", () => changeService("test"))];
      if (state.active !== id) {
        controls.push(button("启用", () => changeService("activate")));
        if (id) controls.push(button("移除", () => changeService("delete")));
      }
      list.append(
        row(
          config.name + (state.active === id ? " · 使用中" : ""),
          [config.address, config.model, config.vision]
            .filter(Boolean)
            .join(" · "),
          ...controls,
        ),
      );
    }
  }
  $("#servicesTab").onclick = () => {
    page("services");
    feedback.textContent = "";
    services().catch((e) => (feedback.textContent = e.message));
  };
  form.onsubmit = async (e) => {
    e.preventDefault();
    feedback.textContent = "保存中…";
    const body = Object.fromEntries(new FormData(form));
    form.elements.secret.value = "";
    try {
      await request("services/save", body);
      form.reset();
      await services();
      feedback.textContent = "已保存，可测试连接或启用。";
    } catch (err) {
      feedback.textContent = err.message;
    }
  };
  $("#createSpace").onclick = () => {
    $("#spaceForm").hidden = !$("#spaceForm").hidden;
    $("#spaceInput").focus();
  };
  $("#spaceForm").onsubmit = (e) => {
    e.preventDefault();
    change("create", { name: $("#spaceInput").value.trim() });
  };
  $("#folderOpen").onclick = $("#addFolder").onclick = choose;
  $("#folderImport").onclick = () => {
    $("#imports").close();
    choose();
  };
  $("#mirror").onchange = (e) =>
    act(() => request("mirror", { mirror: e.target.value }));
  $("#reuseModels").onclick = () => act(() => request("reuse"));
  sync();
}
