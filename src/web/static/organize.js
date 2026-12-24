import { $, node, api } from "./ui.js";

// 浏览器只提交预览凭证和勾选编号，实际路径始终由后端决定。
export function organize(selection, refresh) {
  const box = $("#batch"),
    rows = $("#batchRows"),
    apply = $("#batchApply"),
    topics = $("#batchTopics"),
    status = $("#batchStatus"),
    plan = $("#batchPreview");
  let token,
    revision = 0;
  function reset() {
    revision++;
    token = null;
    rows.replaceChildren();
    status.textContent = "";
    apply.hidden = true;
  }
  function begin(history) {
    reset();
    $("#batchInput").hidden = history;
    box.showModal();
  }
  box.onclose = reset;
  topics.oninput = reset;
  $("#batchOpen").onclick = () => {
    begin(false);
    status.textContent = selection().length
      ? "已选择 " + selection().length + " 项"
      : "请先在资料库勾选文件";
    plan.disabled = !selection().length;
  };
  function line(row) {
    const item = node("label");
    item.append(node("span", row.source + "\n→ " + row.target));
    rows.append(item);
    return item;
  }
  plan.onclick = async () => {
    reset();
    const stamp = revision;
    status.textContent = "正在校验文件并计算目标路径…";
    try {
      const result = await api("organize/preview", {
        ids: selection(),
        topics: topics.value.trim(),
      });
      if (stamp !== revision) return;
      token = result.token;
      for (const row of result.rows) {
        const check = node("input");
        check.type = "checkbox";
        check.checked = true;
        check.value = row.id;
        line(row).prepend(check);
      }
      status.textContent =
        "将移动磁盘上的实际文件。取消勾选可排除个别文件，预览两分钟内有效。";
      apply.hidden = false;
    } catch (e) {
      if (stamp === revision) status.textContent = e.message;
    }
  };
  apply.onclick = async () => {
    const ids = [...rows.querySelectorAll(":checked")].map((x) => x.value);
    if (!ids.length) {
      status.textContent = "请至少选择一项";
      return;
    }
    const url = "organize/apply/" + token;
    reset();
    plan.disabled = true;
    try {
      const result = await api(url, { ids });
      status.textContent =
        "成功 " +
        result.done.length +
        " 项，可在整理记录中逐项撤销。" +
        (result.failed.length ? "未移动文件 " + result.failed.join("、") : "");
      await refresh();
    } catch (e) {
      status.textContent = e.message;
    } finally {
      plan.disabled = false;
    }
  };
  $("#moveHistory").onclick = async () => {
    begin(true);
    const stamp = revision;
    try {
      const history = await api("organize/history", {});
      if (stamp !== revision) return;
      if (!history.length) status.textContent = "暂无批量整理记录";
      for (const row of history) {
        const btn = node("button", row.undone ? "已撤销" : "撤销");
        btn.disabled = row.undone;
        line(row).append(btn);
        btn.onclick = async () => {
          if (!confirm("移回原位置？\n" + row.source)) return;
          btn.disabled = true;
          try {
            await api("organize/undo/" + row.event, {});
            btn.textContent = "已撤销";
            await refresh();
          } catch (e) {
            status.textContent = e.message;
            btn.disabled = false;
          }
        };
      }
    } catch (e) {
      status.textContent = e.message;
    }
  };
}
