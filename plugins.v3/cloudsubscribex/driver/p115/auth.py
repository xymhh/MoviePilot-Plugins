"""115 登录/账户/签到能力（driver-p115）。

从旧栈 ``drive/p115/client.py`` 原样搬出，行为不变；旧 ``P115ClientManager``
继承本 mixin，后续登录/账户全部收敛到 driver 后再删旧壳。
"""

from __future__ import annotations

import copy
import time
from base64 import b64encode
from io import BytesIO
from typing import Any, Dict, Optional

import qrcode
from app.log import logger

try:
    from p115client import P115Client, check_response
    from p115client.const import APP_TO_SSOENT
    PAVAILABLE = True
except ImportError:  # pragma: no cover - 与旧栈一致，缺失时运行期抛明确错误
    P115Client = None  # type: ignore[assignment]
    check_response = None  # type: ignore[assignment]
    APP_TO_SSOENT = {}  # type: ignore[assignment]
    PAVAILABLE = False


class P115CheckinError(RuntimeError):
    """115 签到接口错误。"""


class P115AuthMixin:
    """扫码登录、登录态、账户信息、积分与签到。"""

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

    @classmethod
    def normalize_qrcode_client_type(cls, client_type: Any) -> str:
            normalized = str(client_type or "").strip().lower()
            if normalized in cls.QR_CLIENT_TYPES and normalized in APP_TO_SSOENT:
                return normalized
            return "alipaymini"

    @classmethod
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

    @classmethod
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

    @staticmethod
    def _as_bool(value: Any) -> bool:
            """兼容 115 接口可能返回的布尔、数字和字符串标记。"""
            if isinstance(value, str):
                return value.strip().lower() in {"1", "true", "yes", "on"}
            return bool(value)

    @staticmethod
    def _http_status_code(error: Exception) -> Optional[int]:
            """尽力提取 HTTP 状态码；诊断代码自身不得遮蔽原始异常。"""
            response = getattr(error, "response", None)
            candidates = (
                getattr(error, "status_code", None),
                getattr(response, "status_code", None),
            )
            for value in candidates:
                try:
                    return int(value) if value not in (None, "") else None
                except (TypeError, ValueError):
                    continue
            return None

    def _login_ssoent(self) -> str:
            """返回当前客户端渠道标识，不读取或输出 Cookie 内容。"""
            client = self.client
            for name in ("ssoent", "login_ssoent", "app"):
                try:
                    value = getattr(client, name, None)
                except Exception:
                    continue
                if value not in (None, "") and not callable(value):
                    return str(value)
            return str(APP_TO_SSOENT.get("ios") or "ios") if PAVAILABLE else "unknown"

    @staticmethod
    def _error_summary(error: Exception) -> str:
            """生成有界错误摘要，兼容 p115client 的字典型异常参数。"""
            try:
                message = str(error).strip()
            except Exception:
                message = ""
            name = type(error).__name__
            summary = f"{name}: {message}" if message else name
            return summary[:500]

    def check_login(self) -> bool:
            """检查登录状态，并缓存会员状态供离线下载判断。"""
            if self._login_checked:
                return True
            with self._login_check_lock:
                if self._login_checked:
                    return True
                self.is_vip = False
                self.vip_expire_date = ""
                if not self.client:
                    return False

                last_error = None
                for attempt in range(1, 4):
                    try:
                        user_info = self._rate_limited_call(self.client.user_my_info)
                        if isinstance(user_info, dict) and user_info.get("state"):
                            data = user_info.get("data") or {}
                            vip_data = data.get("vip") or {}
                            uname = data.get("uname", "未知")
                            self.is_vip = (
                                    self._as_bool(vip_data.get("is_vip"))
                                    or self._as_bool(vip_data.get("is_forever"))
                            )
                            self.vip_expire_date = "永久" if self._as_bool(vip_data.get("is_forever")) \
                                else str(vip_data.get("expire_str") or "")
                            vip_text = "会员" if self.is_vip else "非会员"
                            if self.is_vip and self.vip_expire_date:
                                vip_text = f"{vip_text}（有效期：{self.vip_expire_date}）"
                            self._login_checked = True
                            logger.info(f"115 登录成功: {uname}，会员状态: {vip_text}")
                            return True
                        error_msg = str(
                            (user_info or {}).get("error")
                            or (user_info or {}).get("message")
                            or "接口未返回原因"
                        )
                        if any(kw in error_msg for kw in ("未登录", "重新登录", "已过期", "invalid", "login")):
                            logger.error(f"115 登录凭证无效：{error_msg}")
                            return False
                        last_error = error_msg
                    except Exception as e:
                        last_error = e
                        logger.debug(
                            f"检查 115 登录网络波动（第 {attempt}/3 次）："
                            f"{self._error_summary(e)}"
                        )
                        if attempt < 3:
                            time.sleep(0.5 * attempt)
                            continue
                logger.error(
                    f"检查 115 登录状态失败（已重试 3 次）："
                    f"HTTP={self._http_status_code(last_error) if isinstance(last_error, Exception) else 'unknown'}，"
                    f"ssoent={self._login_ssoent()}，"
                    f"{self._error_summary(last_error) if isinstance(last_error, Exception) else last_error}"
                )
                return False

    def get_account_info(self, cache_ttl: int = 3600) -> Dict[str, Any]:
            """返回配置页展示所需的脱敏账号和容量信息。"""
            if not self.client:
                return {"connected": False, "error": "115客户端未连接"}

            cached = self._account_info_cache.get("account") if cache_ttl > 0 else None
            if isinstance(cached, dict):
                return copy.deepcopy(cached)
            with self._account_info_lock:
                cached = self._account_info_cache.get("account") if cache_ttl > 0 else None
                if isinstance(cached, dict):
                    return copy.deepcopy(cached)

                try:
                    user_response = self._rate_limited_call(self.client.user_my_info)
                    check_response(user_response)
                    user_data = user_response.get("data") or {}
                    vip_data = user_data.get("vip") or {}
                    face_data = user_data.get("face") or {}

                    space_data = {}
                    try:
                        space_response = self._rate_limited_call(
                            self.client.fs_index_info, payload=0
                        )
                        check_response(space_response)
                        space_data = (
                                (space_response.get("data") or {}).get("space_info") or {}
                        )
                    except Exception as error:
                        logger.warning(
                            f"获取115空间信息失败但登录仍有效："
                            f"HTTP={self._http_status_code(error) or 'unknown'}，"
                            f"ssoent={self._login_ssoent()}，{self._error_summary(error)}"
                        )

                    is_forever = self._as_bool(vip_data.get("is_forever"))
                    account_info = {
                        "connected": True,
                        "user": {
                            "name": str(user_data.get("uname") or "未知用户"),
                            "avatar": str(face_data.get("face_s") or ""),
                            "is_vip": self._as_bool(vip_data.get("is_vip")) or is_forever,
                            "is_forever_vip": is_forever,
                            "vip_expire_date": (
                                "永久" if is_forever
                                else str(vip_data.get("expire_str") or "")
                            ),
                        },
                        "storage": {
                            "total": str(
                                (space_data.get("all_total") or {}).get("size_format") or ""
                            ),
                            "used": str(
                                (space_data.get("all_use") or {}).get("size_format") or ""
                            ),
                            "remaining": str(
                                (space_data.get("all_remain") or {}).get("size_format") or ""
                            ),
                        },
                    }
                except Exception as error:
                    logger.debug(f"获取115账号信息失败：{self._error_summary(error)}")
                    account_info = {
                        "connected": False,
                        "error": "账号信息不可用，请检查 Cookie 后重试",
                    }

                if cache_ttl > 0:
                    self._account_info_cache.set(
                        "account",
                        account_info,
                        ttl=max(1, int(cache_ttl)),
                    )
                return copy.deepcopy(account_info)

    def get_points_balance(self) -> Optional[int]:
            """获取 115 账号当前累积的枫叶积分总额。"""
            if not self.client:
                return None

            # 1. 优先通过 user_points_balance 读取精准余额
            if hasattr(self.client, "user_points_balance"):
                try:
                    resp = check_response(self.client.user_points_balance())
                    data = resp.get("data") if isinstance(resp, dict) else resp
                    if isinstance(data, dict):
                        for key in ("balance", "total_points", "points", "surplus", "all_points", "point"):
                            val = data.get(key)
                            if val is not None:
                                try:
                                    return int(val)
                                except (TypeError, ValueError):
                                    logger.debug("get_points_balance 分支忽略异常", exc_info=True)
                    elif data is not None:
                        try:
                            return int(data)
                        except (TypeError, ValueError):
                            logger.debug("get_points_balance 分支忽略异常", exc_info=True)
                except Exception as error:
                    logger.debug(f"读取 115 枫叶余额失败: {error}", exc_info=True)

            # 2. 备选通过 user_points_sign 签到数据读取
            if hasattr(self.client, "user_points_sign"):
                try:
                    resp = check_response(self.client.user_points_sign())
                    data = resp.get("data") if isinstance(resp, dict) else resp
                    if isinstance(data, dict):
                        for key in ("total_points", "balance", "points", "all_points", "user_points"):
                            val = data.get(key)
                            if val is not None:
                                try:
                                    return int(val)
                                except (TypeError, ValueError):
                                    logger.debug("get_points_balance 分支忽略异常", exc_info=True)
                except Exception as error:
                    logger.debug(f"读取 115 枫叶余额失败: {error}", exc_info=True)

            return None

    def checkin(self, mode: str = "normal") -> Dict[str, Any]:
            """每日签到并领取枫叶。"""
            if not PAVAILABLE:
                raise P115CheckinError("p115client 未安装，无法执行 115 签到")
            if not self.client:
                raise P115CheckinError("115 客户端未初始化")

            # 1. 查询签到状态
            status = check_response(self.client.user_points_sign())
            data = status.get("data") or {}

            already_checked_in = (int(data.get("is_sign_today") or 0) == 1)
            days = data.get("continuous_day")

            # 尝试从状态响应中提取当前总积分
            current_points = None
            for key in ("total_points", "balance", "points", "all_points", "user_points"):
                val = data.get(key)
                if val is not None:
                    try:
                        current_points = int(val)
                        break
                    except (TypeError, ValueError):
                        logger.debug("checkin 分支忽略异常", exc_info=True)

            if already_checked_in:
                if current_points is None:
                    current_points = self.get_points_balance()
                points_display = f"，当前枫叶: {current_points}" if current_points is not None else ""
                days_display = f"，连续签到 {days} 天" if days else ""
                return {
                    "success": True,
                    "already_checked_in": True,
                    "status": "今日已签到",
                    "message": f"今日已签到{days_display}{points_display}",
                    "signin_points": 0,
                    "points_change": 0,
                    "points_after": current_points,
                    "signin_days": days,
                    "status_code": 200,
                    "details": {
                        "status": "今日已签到",
                        "current_points": current_points,
                        "continuous_days": days or 0,
                    },
                }

            # 2. 尚未签到，执行签到
            result = check_response(self.client.user_points_sign_post())
            result_data = result.get("data") or {}
            points = int(result_data.get("points_num") or 0)
            days = result_data.get("continuous_day") or days

            after_points = None
            for key in ("total_points", "balance", "points", "all_points", "user_points"):
                val = result_data.get(key)
                if val is not None:
                    try:
                        after_points = int(val)
                        break
                    except (TypeError, ValueError):
                        logger.debug("checkin 分支忽略异常", exc_info=True)

            if after_points is None:
                after_points = self.get_points_balance()

            if after_points is None and current_points is not None:
                after_points = current_points + points

            points_display = f"，当前枫叶: {after_points}" if after_points is not None else ""
            return {
                "success": True,
                "status": "签到成功",
                "message": f"签到成功，获得 {points} 枫叶{points_display}，连续签到 {days or 0} 天",
                "signin_points": points,
                "points_change": points,
                "points_after": after_points,
                "signin_days": days,
                "status_code": 200,
                "details": {
                    "status": "签到成功",
                    "reward_points": points,
                    "current_points": after_points,
                    "continuous_days": days or 0,
                },
            }
