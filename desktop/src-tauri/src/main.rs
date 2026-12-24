//! 桌面壳只管理窗口和服务生命周期，不向网页开放原生系统命令。
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]
mod backend;
mod folders;
use std::sync::Mutex;
use tauri::{Manager, RunEvent, WebviewUrl, WebviewWindowBuilder};

fn main() {
    let smoke = std::env::args().any(|arg| arg == "--smoke-test");
    let app = tauri::Builder::default()
        .setup(move |app| {
            let home = std::env::var_os("MULTIMODAL_HOME")
                .map(std::path::PathBuf::from)
                .unwrap_or(app.path().app_data_dir()?);
            let (service, url) = backend::Backend::launch(
                app.handle().clone(),
                &app.path().resource_dir()?,
                &home,
            )?;
            let allowed = url.clone();
            let mut window = WebviewWindowBuilder::new(app, "main", WebviewUrl::External(url))
                .title("知屿 · 本地知识库")
                .inner_size(1220., 820.)
                .min_inner_size(760., 540.)
                .disable_drag_drop_handler()
                .on_navigation(move |target| {
                    target.origin() == allowed.origin() && target.path().starts_with(allowed.path())
                });
            if smoke {
                // 原生 WebView 验证前端已渲染资料列表，再通过正常关窗路径退出。
                window = window
                    .visible(false)
                    .on_page_load(|win, _| {
                        let _ = win.eval(r#"const check=setInterval(()=>{if(document.querySelector('.tools h2')?.textContent.includes('全部论文')){clearInterval(check);document.title='zhiyu-smoke-ok'}},150)"#);
                    })
                    .on_document_title_changed(|window, title| {
                        if title == "zhiyu-smoke-ok" {
                            println!("ZHIYU_WEBVIEW_READY");
                            let _ = window.close();
                        }
                    });
            }
            window.build()?;
            app.manage(Mutex::new(Some(service)));
            Ok(())
        })
        .build(tauri::generate_context!())
        .expect("桌面工作台启动失败");
    app.run(|handle, event| {
        if matches!(event, RunEvent::Exit) {
            if let Some(service) = handle.try_state::<Mutex<Option<backend::Backend>>>() {
                drop(service.lock().unwrap().take());
            }
        }
    });
}
