import { $, api, node } from "./ui.js";

// 逐个发送文件，保留每个文件的结果，单个错误不阻断后续导入。
export function imports(refresh) {
  const panel = $("#imports"),
    picker = $("#picker"),
    log = $("#log"),
    choose = $("#choose");
  let busy = false;
  $("#import").onclick = () => panel.showModal();
  choose.onclick = () => picker.click();
  picker.onchange = () => {
    upload([...picker.files]);
    picker.value = "";
  };
  panel.ondragover = (e) => e.preventDefault();
  panel.ondrop = (e) => {
    e.preventDefault();
    upload([...e.dataTransfer.files]);
  };
  async function upload(files) {
    if (busy || !files.length) return;
    busy = choose.disabled = true;
    log.replaceChildren();
    try {
      for (const [i, file] of files.entries()) {
        const line = node("p", file.name + " · 正在建立索引…");
        log.append(line);
        choose.textContent = "正在导入 " + (i + 1) + " / " + files.length;
        try {
          if (file.size > 64 * 1024 * 1024) throw Error("超过 64 MiB");
          const result = await api(
            "import?name=" + encodeURIComponent(file.name),
            file,
          );
          line.textContent = result.name
            ? "已导入 · " + result.name
            : "跳过重复内容 · " + file.name;
        } catch (e) {
          line.textContent = file.name + " · " + e.message;
        }
      }
      await refresh();
    } finally {
      busy = choose.disabled = false;
      choose.textContent = "选择文件或拖放到此处";
    }
  }
}

// 移动对话框只接受服务端返回的计划编号，确认时不再提交路径。
export function moves(selected, refresh) {
  const box = $("#moveBox"),
    folder = $("#folder"),
    detail = $("#paths"),
    submit = $("#commit");
  let token = null;
  $("#move").onclick = () => {
    folder.value = "";
    folder.disabled = false;
    detail.textContent = "文件将移入当前目录下的一级子目录。";
    submit.textContent = "预览路径";
    box.showModal();
  };
  box.onclose = () => {
    if (token) api("moves/" + token, {}).catch(() => {});
    token = null;
  };
  $("#moveForm").onsubmit = async (e) => {
    e.preventDefault();
    submit.disabled = true;
    $("#cancelMove").disabled = true;
    box.oncancel = (event) => event.preventDefault();
    try {
      if (!token) {
        const plan = await api("moves", {
          id: selected().id,
          folder: folder.value.trim(),
        });
        token = plan.token;
        detail.textContent =
          "源文件\n" +
          plan.source +
          "\n\n移动至\n" +
          plan.target +
          "\n\n确认将移动磁盘上的实际文件，计划两分钟内有效。";
        folder.disabled = true;
        submit.textContent = "确认移动";
      } else {
        const id = token;
        token = null;
        await api("moves/" + id + "?confirm=true", {});
        box.close();
        $("#reader").close();
        await refresh();
        $("#notice").textContent = "文件已移动，索引已同步";
      }
    } catch (e) {
      detail.textContent = e.message;
      folder.disabled = false;
      submit.textContent = "预览路径";
    } finally {
      submit.disabled = false;
      $("#cancelMove").disabled = false;
      box.oncancel = null;
      if (token) $("#cancelMove").focus();
    }
  };
}
