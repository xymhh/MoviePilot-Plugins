"""115 二维码登录能力（driver-p115）。

从旧栈 ``drive/p115/client.py`` 原样搬出，行为不变；旧 ``P115ClientManager``
继承本 mixin，后续登录/账户全部收敛到 driver 后再删旧壳。
"""

from __future__ import annotations

from base64 import b64encode
from io import BytesIO
from typing import Any, Dict

import qrcode
from app.log import logger

try:
    from p115client import P115Client, check_response
    from p115client.const import APP_TO_SSOENT
except ImportError:  # pragma: no cover - 与旧栈一致，缺失时运行期抛明确错误
    P115Client = None  # type: ignore[assignment]
    check_response = None  # type: ignore[assignment]
    APP_TO_SSOENT = {}  # type: ignore[assignment]


class P115QrAuthMixin:
    """扫码登录：创建会话 + 轮询状态换 Cookie。"""

QR_CLIENT_TYPES = {
        "web": "网页",
        "tv": "TV",
        "115ios": "苹果",
        "115android": "安卓",
        "115ipad": "平板",
        "os_windows": "Windows",
        "os_mac": "macOS",
        "os_linux": "Linux",
        "wechatmini": "微信",
        "alipaymini": "支付宝",
        "harmony": "鸿蒙",
    }

def normalize_qrcode_client_type(cls, client_type: Any) -> str:
        normalized = str(client_type or "").strip().lower()
        if normalized in cls.QR_CLIENT_TYPES and normalized in APP_TO_SSOENT:
            return normalized
        return "alipaymini"

def create_qrcode_login(cls, client_type: str = "alipaymini") -> Dict[str, Any]:
        """创建指定渠道的115扫码登录会话。"""
        if not PAVAILABLE:
            raise RuntimeError("p115client 未安装")
        final_client_type = cls.normalize_qrcode_client_type(client_type)
        response = cls._login_rate_limiter.call(P115Client.login_qrcode_token)
        check_response(response)
        data = response.get("data") or {}
        uid = str(data.get("uid") or "")
        qrcode_time = str(data.get("time") or "")
        sign = str(data.get("sign") or "")
        if not uid or not qrcode_time or not sign:
            raise RuntimeError("115返回的二维码登录参数不完整")
        # login_qrcode 图片接口因客户端渠道变化而返回 405 或非图片内容。
        qrcode_content = str(data.get("qrcode") or "").strip()
        if not qrcode_content:
            qrcode_content = f"https://115.com/scan/dg-{uid}"
        image = qrcode.make(qrcode_content)
        output = BytesIO()
        image.save(output, format="PNG")
        return {
            "uid": uid,
            "time": qrcode_time,
            "sign": sign,
            "client_type": final_client_type,
            "channel_name": cls.QR_CLIENT_TYPES[final_client_type],
            "qrcode": (
                "data:image/png;base64,"
                f"{b64encode(output.getvalue()).decode('ascii')}"
            ),
        }

def check_qrcode_login(
            cls,
            uid: str,
            qrcode_time: str,
            sign: str,
            client_type: str = "alipaymini",
    ) -> Dict[str, Any]:
        """检查扫码状态，确认后返回对应渠道 Cookie。"""
        if not PAVAILABLE:
            raise RuntimeError("p115client 未安装")
        if not uid or not qrcode_time or not sign:
            raise ValueError("二维码登录参数不完整")
        final_client_type = cls.normalize_qrcode_client_type(client_type)
        response = cls._login_rate_limiter.call(
            P115Client.login_qrcode_scan_status,
            {"uid": uid, "time": qrcode_time, "sign": sign},
        )
        check_response(response)
        status_code = (response.get("data") or {}).get("status")
        if status_code == 0 or status_code is None:
            return {"status": "waiting", "message": "等待扫码"}
        if status_code == 1:
            return {"status": "scanned", "message": "已扫码，等待确认"}
        if status_code == -1:
            return {"status": "expired", "message": "二维码已过期"}
        if status_code == -2:
            return {"status": "cancelled", "message": "用户取消登录"}
        if status_code != 2:
            return {"status": "unknown", "message": f"未知二维码状态：{status_code}"}

        result = cls._login_rate_limiter.call(
            P115Client.login_qrcode_scan_result,
            uid,
            app=final_client_type,
        )
        check_response(result)
        cookie_data = (result.get("data") or {}).get("cookie")
        if not isinstance(cookie_data, dict):
            raise RuntimeError("登录成功但115未返回 Cookie")
        cookie = "; ".join(
            f"{name}={value}" for name, value in cookie_data.items() if name and value
        ).strip()
        required_keys = {"UID", "CID", "SEID"}
        cookie_keys = {
            part.split("=", 1)[0].strip()
            for part in cookie.split(";") if "=" in part
        }
        if not cookie or not required_keys.issubset(cookie_keys):
            raise RuntimeError("115返回的 Cookie 缺少 UID、CID 或 SEID")
        return {
            "status": "success",
            "message": f"{cls.QR_CLIENT_TYPES[final_client_type]}渠道登录成功",
            "cookie": cookie,
            "client_type": final_client_type,
        }
