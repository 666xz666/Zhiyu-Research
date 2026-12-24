"""桌面模型配置按宿主实例隔离，密钥只写入系统凭据管理器。"""

from hashlib import sha256
from pathlib import Path
from threading import RLock

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field, SecretStr, ValidationError

from src.llm.settings import endpoint
from src.storage.workspace import Records

try:
    from keyring.errors import KeyringError
except ImportError:
    # 纯 Web 安装不引入桌面凭据管理依赖。
    KeyringError = RuntimeError

SERVICE = "com.xz.zhiyu.model"


class Profile(BaseModel):
    """可公开的模型参数，文本和视觉可分别设置模型。"""

    name: str = Field(min_length=1, max_length=60)
    address: str = Field(min_length=1, max_length=500)
    model: str = Field(min_length=1, max_length=150)
    vision: str = Field(default="", max_length=150)
    secured: bool = False

    def identity(self) -> str:
        """端点或模型变更后必须使用独立凭据与会话。"""
        return sha256(
            self.model_dump_json(exclude={"name", "secured"}).encode()
        ).hexdigest()

    def client(self, visual: bool = False):
        """仅在使用该服务时按编号向钥匙串请求密码。"""
        key = ""
        if self.secured:
            try:
                key = vault().get_password(SERVICE, self.identity())
            except (KeyringError, ImportError, OSError, RuntimeError):
                raise ValueError("无法读取系统钥匙串，请检查访问权限") from None
            if not key:
                raise ValueError("系统钥匙串中没有此服务的密钥")
        return endpoint(
            self.address, self.vision if visual and self.vision else self.model, key
        )


class Credentials(Profile):
    """输入密钥不参与持久化与响应。"""

    secret: SecretStr = SecretStr("")


def vault():
    """显式使用操作系统后端，不回退至明文存储。"""
    import sys

    if sys.platform == "darwin":
        from keyring.backends.macOS import Keyring
    elif sys.platform == "win32":
        from keyring.backends.Windows import WinVaultKeyring as Keyring
    else:
        from keyring.backends.SecretService import Keyring
    return Keyring()


class Profiles:
    """保持可切换的服务列表，使用原子快照固定各任务的执行目标。"""

    def __init__(self, home: Path):
        self.records = Records(home)
        self.lock = RLock()
        self.data = self.records.read("models").get(
            "profiles", {"active": "", "entries": {}}
        )

    def active(self) -> Profile | None:
        with self.lock:
            key = self.data["active"]
            return Profile(**self.data["entries"][key]) if key else None

    def routes(self) -> APIRouter:
        """仅由带随机路径的桌面宿主挂载。"""
        router = APIRouter(prefix="/api/desktop/services")

        @router.get("")
        def listing():
            return self.data

        @router.post("/save")
        async def save(request: Request):
            # 手动校验并脱敏，避免框架在 422 响应中回显密码输入。
            try:
                body = Credentials.model_validate(await request.json())
            except (ValidationError, ValueError):
                raise ValueError("请检查服务名称、接口地址和模型名") from None
            key = body.secret.get_secret_value().strip()
            profile = Profile(
                name=body.name.strip(),
                address=body.address.strip().rstrip("/"),
                model=body.model.strip(),
                vision=body.vision.strip(),
                secured=bool(key),
            )
            endpoint(profile.address, profile.model, key)
            ident = profile.identity()
            with self.lock:
                if key:
                    try:
                        vault().set_password(SERVICE, ident, key)
                    except (KeyringError, ImportError, OSError, RuntimeError):
                        raise ValueError("系统钥匙串写入失败，未保存配置") from None
                entries = {**self.data["entries"], ident: profile.model_dump()}
                updated = {"active": self.data["active"], "entries": entries}
                self.records.save("models", "profiles", updated)
                self.data = updated
            return {"id": ident}

        @router.post("/{action}/{key}")
        def change(action: str, key: str):
            """切换与删除均限定在已保存的本机配置，测试仅发送固定问题。"""
            ident = "" if key == "default" else key
            with self.lock:
                entries = self.data["entries"].copy()
                if ident and ident not in entries:
                    raise ValueError("模型配置不存在")
                if action == "test":
                    if ident:
                        client = Profile(**entries[ident]).client()
                    else:
                        from src.llm import create_provider
                        from src.llm.settings import configured_provider

                        client = create_provider(configured_provider())
                else:
                    if action == "delete":
                        if not ident or ident == self.data["active"]:
                            raise ValueError("请先切换至其他服务")
                        if entries.pop(ident)["secured"]:
                            try:
                                vault().delete_password(SERVICE, ident)
                            except (KeyringError, ImportError, OSError, RuntimeError):
                                raise ValueError("无法移除钥匙串中的凭据") from None
                        ident = self.data["active"]
                    elif action != "activate":
                        raise ValueError("未知模型操作")
                    updated = {"active": ident, "entries": entries}
                    self.records.save("models", "profiles", updated)
                    self.data = updated
                    return {"ok": True}
            result = client.generate(
                '仅返回 JSON 对象 {"ok":true}', {"probe": "ping"}, 128
            )
            if result.data.get("ok") is not True:
                raise ValueError("返回结果未通过 JSON 格式校验")
            return {"ok": True}

        return router
