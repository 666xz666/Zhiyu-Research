// 所有请求从同一入口发出，桌面壳仅需加载本地同源页面。
export const $ = (selector) => document.querySelector(selector);
export function node(tag, value) {
  const el = document.createElement(tag);
  if (value) el.textContent = value;
  return el;
}
export async function api(url, body) {
  const file = body instanceof File;
  const response = await fetch(
    "/api/" + url,
    body === undefined
      ? {}
      : {
          method: "POST",
          headers: {
            "X-Zhiyu": "workspace",
            "Content-Type": file
              ? "application/octet-stream"
              : "application/json",
          },
          body: file ? body : JSON.stringify(body),
        },
  );
  if (!response.ok) {
    const detail = (await response.json().catch(() => null))?.detail;
    throw Error(
      typeof detail === "string"
        ? detail
        : "无法完成请求，请检查输入或刷新重试",
    );
  }
  return response.json();
}

// 主题与透明效果独立保存，不持久化外发授权。
export function appearance() {
  const system = matchMedia("(prefers-color-scheme: dark)");
  const theme = $("#theme"),
    glass = $("#glass");
  theme.value = localStorage.getItem("theme") || "auto";
  function apply() {
    document.documentElement.dataset.theme =
      theme.value === "auto"
        ? system.matches
          ? "dark"
          : "light"
        : theme.value;
    const enabled = localStorage.getItem("glass") !== "off";
    document.documentElement.classList.toggle("solid", !enabled);
    glass.setAttribute("aria-pressed", String(enabled));
    glass.title = enabled ? "关闭液态玻璃" : "开启液态玻璃";
  }
  theme.onchange = () => {
    localStorage.setItem("theme", theme.value);
    apply();
  };
  glass.onclick = () => {
    localStorage.setItem(
      "glass",
      glass.getAttribute("aria-pressed") === "true" ? "off" : "on",
    );
    apply();
  };
  system.addEventListener("change", apply);
  apply();
}
