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


def checked_directory_pages(client, cid, iterator, paced_call, check_response):
    """Reject gaps, changing totals and incomplete iterator results."""
    options = get_ios_ua_app(app=False)
    pages = iter(iterator(client, cid, cooldown=1.5, **options)) if iterator else None
    offset, total = 0, None
    seen = set()
    while True:
        if pages is None:
            page = paced_call(client.fs_files, dict(cid=cid, limit=1150, offset=offset, show_dir=1), **options)
            check_response(page)
        else:
            page = next(pages, None)
            if page is None:
                if total is not None and offset != total:
                    raise ValueError('115 目录分页提前结束')
                return
        data = page.get('data')
        if not isinstance(data, list) or int(page.get('offset', offset)) != offset:
            raise ValueError('115 目录分页内容或位置异常')
        if page.get('count') is not None:
            count = int(page['count'])
            if total is not None and count != total:
                raise ValueError('115 目录总数已变化')
            total = count
        for item in data:
            key = item.get('fid') or item.get('id') or item.get('cid')
            if key:
                if str(key) in seen:
                    raise ValueError('115 目录分页重复')
                seen.add(str(key))
        offset += len(data)
        if total is not None and (offset > total or (not data and offset < total)):
            raise ValueError('115 目录条数不符')
        yield page
        if pages is None and (offset == total or (total is None and len(data) < 1150)):
            return
