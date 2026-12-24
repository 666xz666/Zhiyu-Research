//! 通过标准管道管理随应用分发的本地服务，无需 shell 或系统 Python。
use std::{
    io::{self, BufRead, BufReader, Write},
    net::{SocketAddr, TcpStream},
    path::Path,
    process::{Child, Command, Stdio},
    sync::mpsc,
    thread,
    time::{Duration, Instant},
};
use tauri::Url;

pub struct Backend(Child, crate::folders::Input);

impl Backend {
    /// 从应用资源目录启动服务，校验握手地址并等待 HTTP 就绪。
    pub fn launch(app: tauri::AppHandle, resources: &Path, home: &Path) -> io::Result<(Self, Url)> {
        let executable = resources
            .join("backend")
            .join(format!("zhiyu-service{}", std::env::consts::EXE_SUFFIX));
        std::fs::create_dir_all(home)?;
        let mut command = Command::new(executable);
        command
            .current_dir(home)
            .env("MULTIMODAL_HOME", home)
            .stdin(Stdio::piped())
            .stdout(Stdio::piped());
        #[cfg(windows)]
        {
            use std::os::windows::process::CommandExt;
            command.creation_flags(0x08000000);
        }
        let mut child = command.spawn()?;
        let input = std::sync::Arc::new(std::sync::Mutex::new(child.stdin.take()));
        let mut backend = Self(child, input.clone());
        let stdout = backend.0.stdout.take().unwrap();
        let (tx, rx) = mpsc::channel();
        thread::spawn(move || {
            let mut reader = BufReader::new(stdout);
            let mut line = String::new();
            if reader.read_line(&mut line).is_ok() {
                let _ = tx.send(line);
            }
            crate::folders::listen(reader, input, app);
        });
        let line = rx
            .recv_timeout(Duration::from_secs(60))
            .map_err(|_| io::Error::other("服务启动超时"))?;
        let url = validate(line.trim())?;
        let addr = SocketAddr::from(([127, 0, 0, 1], url.port().unwrap()));
        let deadline = Instant::now() + Duration::from_secs(30);
        while Instant::now() < deadline {
            if backend.0.try_wait()?.is_some() {
                return Err(io::Error::other("本地服务提前退出"));
            }
            if ready(addr, url.path()) {
                return Ok((backend, url));
            }
            thread::sleep(Duration::from_millis(100));
        }
        Err(io::Error::other("本地服务未就绪"))
    }
}

/// 只接受子进程分配的本机端口和单段随机路径。
fn validate(raw: &str) -> io::Result<Url> {
    let url = Url::parse(raw).map_err(|_| io::Error::other("握手失败"))?;
    let segment = url.path().trim_matches('/');
    if url.scheme() != "http"
        || url.host_str() != Some("127.0.0.1")
        || url.port().is_none()
        || !url.username().is_empty()
        || url.password().is_some()
        || url.query().is_some()
        || url.fragment().is_some()
        || !url.path().ends_with('/')
        || segment.len() != 43
        || !segment
            .bytes()
            .all(|b| b.is_ascii_alphanumeric() || b == b'-' || b == b'_')
    {
        return Err(io::Error::other("拒绝未知服务地址"));
    }
    Ok(url)
}

/// 健康检查直接连接已校验的回环地址，不经过代理。
fn ready(addr: SocketAddr, base: &str) -> bool {
    let Ok(mut stream) = TcpStream::connect_timeout(&addr, Duration::from_millis(300)) else {
        return false;
    };
    let _ = stream.set_read_timeout(Some(Duration::from_secs(1)));
    let mut status = String::new();
    write!(
        stream,
        "GET {base}api/health HTTP/1.1\r\nHost: {addr}\r\nConnection: close\r\n\r\n"
    )
    .is_ok()
        && BufReader::new(stream).read_line(&mut status).is_ok()
        && status.starts_with("HTTP/1.1 200 ")
}

impl Drop for Backend {
    /// 优先通知正常退出，长时间无响应时仅终止本应用启动的子进程。
    fn drop(&mut self) {
        drop(self.1.lock().unwrap().take());
        for _ in 0..60 {
            if let Ok(Some(_)) = self.0.try_wait() {
                return;
            }
            thread::sleep(Duration::from_millis(100));
        }
        let _ = self.0.kill();
        let _ = self.0.wait();
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn handshake_is_loopback_only() {
        let token = "a".repeat(43);
        assert!(validate(&format!("http://127.0.0.1:12345/{token}/")).is_ok());
        assert!(validate(&format!("http://example.org:12345/{token}/")).is_err());
        assert!(validate("http://127.0.0.1:12345/").is_err());
    }
}
