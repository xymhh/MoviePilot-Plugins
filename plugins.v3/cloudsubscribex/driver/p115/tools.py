# tools.py —— 115 iOS UA（移植自 P115DiskX tools.py 的 UA 部分）。
"""iOS UA：P115DiskX 全驱动每次 client 调用都带 ``**get_ios_ua_app(...)``。

只搬 UA 相关：代理函数 transport.py 已有（与 P115DiskX tools.py 逐行
同款），RateLimiter 不搬（CSX 用 DriveRateLimiter + guarded_call 替代）。
"""

from __future__ import annotations

from typing import Any, Dict

#: iOS 115 网盘 UA（P115DiskX tools.py 同款：115wangpan_ios/36.2.20）。
IOS_UA = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 17_5_1 like Mac OS X) "
    "AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E148 115wangpan_ios/36.2.20"
)

__all__ = ["IOS_UA", "get_ios_ua_app"]


def get_ios_ua_app(app: bool = True) -> Dict[str, Any]:
    """取 iOS 设备 UA（+ 可选 app 参数），供 client 调用时 ``**`` 展开。

    - ``app=True``（默认）：``{"headers": {"user-agent": IOS_UA},
      "app": "ios"}``，给 ``*_app`` 接口（fs_dir_getid_app /
      fs_makedirs_app / fs_delete_app / fs_rename_app / fs_move_app /
      fs_copy_app）。
    - ``app=False``：只有 ``headers``，给 web 接口（fs_dir_getid /
      fs_files_iter / get_id_to_path / get_attr / upload_gettoken …），
      app 参数保持库默认（web）。
    """
    kwargs: Dict[str, Any] = {"headers": {"user-agent": IOS_UA}}
    if app:
        kwargs["app"] = "ios"
    return kwargs
