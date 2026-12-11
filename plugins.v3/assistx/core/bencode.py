"""最小 bencode 编码器（零依赖，助手 X 专用）。

只用于把一条盘搜资源编码成 MoviePilot 能识别的“合成种子”，让 MP 把
enclosure 交给插件的下载入口；不实现 BT 真实下载，也不依赖任何 CSX 代码。
字符串统一按 UTF-8 编码，字典键按字节序排序。
"""

from __future__ import annotations

from typing import Any


def encode(value: Any) -> bytes:
    """把 Python 值编码为 bencode 字节串。

    :param value: 支持 int / bytes / str / list / tuple / dict（键为 str 或 bytes）
    :return: bencode 字节串
    :raises TypeError: 传入不支持的类型或 bool 时抛出
    """
    if isinstance(value, bool):
        raise TypeError("bencode 不支持 bool，请显式转换为 int")
    if isinstance(value, int):
        return b"i%de" % value
    if isinstance(value, bytes):
        return b"%d:%s" % (len(value), value)
    if isinstance(value, str):
        return encode(value.encode("utf-8"))
    if isinstance(value, (list, tuple)):
        return b"l" + b"".join(encode(item) for item in value) + b"e"
    if isinstance(value, dict):
        pairs = [
            (key if isinstance(key, bytes) else str(key).encode("utf-8"), item)
            for key, item in value.items()
        ]
        pairs.sort(key=lambda pair: pair[0])
        return b"d" + b"".join(encode(k) + encode(v) for k, v in pairs) + b"e"
    raise TypeError(f"bencode 不支持的类型：{type(value).__name__}")


def build_torrent(snapshot: Any, files: Any = None) -> bytes:
    """把一条分享快照编码为单文件合成种子。

    固定字段：announce=http://localhost/announce，info.length=0，
    piece length=16384，pieces=sha1(空内容)。comment 写入 assistx_sid，
    下载入口从 comment 回读 sid，不依赖真实 BT 下载。
    """
    import hashlib

    sid = str(getattr(snapshot, "sid", "") or "")
    title = str(getattr(snapshot, "title", "") or "助手X 分享")
    info = {
        "name": title,
        "piece length": 16384,
        "pieces": hashlib.sha1(b"").digest(),
        "length": 0,
    }
    payload = {
        "announce": "http://localhost/announce",
        "comment": f"assistx_sid={sid}",
        "created by": "AssistantX",
        "encoding": "UTF-8",
        "info": info,
    }
    return encode(payload)


def parse_sid(content: bytes) -> str:
    """从种子字节串中读取 assistx_sid；不是本插件的种子返回空串。"""
    if not content:
        return ""
    marker = b"assistx_sid="
    head = bytes(content)[:8192]
    index = head.find(marker)
    if index < 0:
        return ""
    # comment 形如 <长度>:assistx_sid=<sid>，回读长度前缀防止误拼后续内容
    cursor = index - 1
    if cursor < 0 or head[cursor:cursor + 1] != b":":
        return ""
    end = cursor
    cursor -= 1
    while cursor >= 0 and head[cursor:cursor + 1].isdigit():
        cursor -= 1
    try:
        length = int(head[cursor + 1:end])
    except (TypeError, ValueError):
        return ""
    comment = head[index:index + length]
    parts = comment.split(b"=", 1)
    if len(parts) != 2:
        return ""
    return parts[1].decode("utf-8", "ignore").strip()
