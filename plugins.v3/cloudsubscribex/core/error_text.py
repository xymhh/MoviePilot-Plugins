"""兼容转接：实现已搬到 domain/error_text.py，本模块只留重导出。

老 import 路径照常用；新代码请直接从 domain.error_text import。
"""

from ..domain.error_text import describe_upload_error, sanitize_error_text

__all__ = ["sanitize_error_text", "describe_upload_error"]
