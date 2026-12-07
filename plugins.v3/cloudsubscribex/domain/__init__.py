"""纯层（domain）：只放无 I/O、无业务状态的纯逻辑。

规则：只能依赖标准库（日志可用 ``app.log``，测试里会被 mock）。
上层（core / search / subscribe / organize …）只能往下依赖本层，
本层绝不反向依赖上层。P2 第 0 步建层。
"""

__all__: list[str] = []
