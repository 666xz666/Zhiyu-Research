"""受管缓存与只读外部权重共用固定摘要清单。"""

from collections.abc import Callable
from pathlib import Path
from threading import RLock

from src.embeddings.assets import DIGESTS, REPOS, obtain, verify

NAMES = {"bge": "BGE-M3", "siglip": "SigLIP 2", "ranker": "mMARCO MiniLM"}


class Models:
    """仅将完整、通过校验的模型目录设为外部来源。"""

    def __init__(self, root: Path, external: dict[str, Path], source: str) -> None:
        """Args:
        root: 受管缓存的写入位置。
        external: 已被用户授权的各模型目录。
        source: 下载源策略。
        """
        self.root = root
        self.external = external
        self.source = source
        self.lock = RLock()
        self.checked = {}

    def directory(self, kind: str) -> Path:
        """选择外部目录或应用缓存。"""
        return self.external.get(kind, self.root / kind)

    @staticmethod
    def names(kind: str) -> list[str]:
        """返回当前模型的必需文件清单。"""
        return [name for key, name in DIGESTS if key == kind]

    def inspect(self) -> list[dict]:
        """轻量检查文件完整性状态，不在界面轮询时重复哈希大文件。"""
        rows = []
        for kind, title in NAMES.items():
            folder = self.directory(kind)
            sizes = []
            valid = True
            missing = []
            for name in self.names(kind):
                path = folder / name
                try:
                    stat = path.stat()
                    if not path.is_file():
                        raise FileNotFoundError
                except OSError:
                    missing.append(name)
                    continue
                sizes.append(stat.st_size)
                valid &= self.checked.get(path) == (
                    stat.st_size,
                    stat.st_mtime_ns,
                    stat.st_ino,
                )
            rows.append(
                {
                    "kind": kind,
                    "title": title,
                    "path": str(folder),
                    "external": kind in self.external,
                    "size": sum(sizes),
                    "missing": missing,
                    "verified": valid and not missing,
                }
            )
        return rows

    def resolve(
        self,
        kind: str,
        name: str,
        progress: Callable | None = None,
        download: bool = True,
    ) -> Path:
        """按需读入已校验模型文件，外部目录永不写入。

        Args:
            kind: 模型标识。
            name: 固定文件名。
            progress: 下载进度回调。
            download: 是否允许补齐受管目录内的缺失文件。
        Returns:
            校验后的文件路径。
        """
        with self.lock:
            digest = DIGESTS[kind, name]
            path = self.directory(kind) / name
            if not path.is_file():
                if not download or kind in self.external:
                    raise ValueError("模型文件不可用，请检查目录或切回受管缓存")
                obtain(self.root, kind, name, self.source, progress)
            stat = path.stat()
            stamp = (stat.st_size, stat.st_mtime_ns, stat.st_ino)
            if self.checked.get(path) != stamp or not download:
                self.checked.pop(path, None)
                verify(path, digest)
                self.checked[path] = stamp
            return path

    def link(self, root: Path) -> list[str]:
        """识别模型总目录或单个模型目录，所有候选核验完成后再切换。

        Args:
            root: 原生对话框授权路径。
        Returns:
            通过校验的模型名称。
        """
        found = {}
        for kind in REPOS:
            names = self.names(kind)
            for folder in (root / kind, root):
                if all((folder / name).is_file() for name in names):
                    for name in names:
                        path = folder / name
                        if not path.resolve().is_relative_to(root):
                            raise ValueError("外部模型链接超出选择范围")
                        verify(path, DIGESTS[kind, name])
                        stat = path.stat()
                        self.checked[path] = (
                            stat.st_size,
                            stat.st_mtime_ns,
                            stat.st_ino,
                        )
                    found[kind] = folder
                    break
        if not found:
            raise ValueError(
                "未找到完整模型，请选择 models 或 bge、siglip、ranker 目录"
            )
        with self.lock:
            self.external.update(found)
        return [NAMES[k] for k in found]
