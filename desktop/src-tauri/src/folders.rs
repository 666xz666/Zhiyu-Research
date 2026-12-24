//! 原生目录授权只走父子进程管道，页面不能直接指定系统路径。
use std::{
    io::{BufRead, Write},
    process::ChildStdin,
    sync::{Arc, Mutex},
};

pub type Input = Arc<Mutex<Option<ChildStdin>>>;

/// 只处理约定的目录请求，其他输出直接排空。文件夹对话框在系统主线程创建。
pub fn listen(reader: impl BufRead, input: Input, app: tauri::AppHandle) {
    for line in reader.lines().map_while(Result::ok) {
        let title = match line.as_str() {
            "ZHIYU_PICK:source" => "选择原路径索引目录",
            "ZHIYU_PICK:models" => "选择已有模型目录",
            _ => continue,
        };
        let sink = input.clone();
        if app
            .run_on_main_thread(move || {
                let folder = rfd::FileDialog::new().set_title(title).pick_folder();
                let path = folder.as_deref().and_then(|p| p.to_str());
                if let Some(pipe) = sink.lock().unwrap().as_mut() {
                    let _ = writeln!(pipe, "{}", serde_json::to_string(&path).unwrap());
                }
            })
            .is_err()
        {
            break;
        }
    }
}
