"""115 网盘驱动自描述规范与表单声明。"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from .client import P115CheckinError, P115ClientManager
from .provider import create_p115_provider
from ...domain.definitions import (
    CheckinDefinition,
    DriverDefinition,
    FieldSpec,
    GroupSpec,
    build_checkin_definition,
)
from ...domain.driver_registry import DriverRegistry


@DriverRegistry.register
class P115DriverDefinition(DriverDefinition):
    """115 网盘驱动规范。"""

    id = "115"
    name = "115网盘"
    icon = "mdi-cloud-outline"
    order = 10
    qrcode_service_type = P115ClientManager
    qrcode_credentials = {"cookie": "cookies"}
    qrcode_required_credentials = ("cookie",)
    qrcode_hint = "请使用115客户端扫描二维码"
    qrcode_channels = (
        {"title": "网页", "value": "web"},
        {"title": "TV", "value": "tv"},
        {"title": "苹果", "value": "115ios"},
        {"title": "安卓", "value": "115android"},
        {"title": "iPad", "value": "115ipad"},
        {"title": "Windows", "value": "os_windows"},
        {"title": "MacOS", "value": "os_mac"},
        {"title": "Linux", "value": "os_linux"},
        {"title": "微信", "value": "wechatmini"},
        {"title": "支付宝", "value": "alipaymini"},
        {"title": "鸿蒙", "value": "harmony"},
    )

    @classmethod
    def get_checkin_definition(cls) -> Optional[CheckinDefinition]:
        """自动注册 115 签到契约：仅声明与驱动默认值不同的差异项。"""
        return build_checkin_definition(
            cls,
            key="p115",
            name="115 网盘",
            order=50,
            points_label="枫叶",
            drive_key="115",
            credential_attrs=("_cookies",),
            credential_keys=("cookies",),
            error_types=(P115CheckinError,),
            hint="请先配置并保存 115 Cookie",
            group_title="115 网盘签到",
            enable_label="启用每日签到并领取枫叶",
            enable_hint="复用已配置的 115 Cookie；每天先检查签到状态，未签到时自动领取枫叶。",
            enable_cols=12,
        )

    @classmethod
    def get_config_groups(cls, context: Optional[Dict[str, Any]] = None) -> List[GroupSpec]:
        return [
            GroupSpec(
                tab="115",
                title="115账号",
                hide_heading=True,
                fields=[
                    FieldSpec(
                        key="account_info",
                        type="account",
                        account_key="drive:115",
                        cols=12,
                    ),
                    FieldSpec(
                        key="cookies",
                        label="115 Cookie",
                        type="password",
                        default="",
                        hint="可直接填写或点击右侧二维码按钮扫码登录",
                        scan_provider="115",
                        cols=12,
                    ),
                    FieldSpec(
                        key="p115_transfer_path",
                        label="网盘转存路径",
                        type="cloud-directory",
                        placeholder="/",
                        default="/",
                        drive_provider="115",
                        hint="115 分享和离线任务先保存到此路径，跨盘临时目录也创建在此路径下。",
                        cols=6,
                    ),
                    FieldSpec(
                        key="p115_media_path",
                        label="媒体库目录",
                        type="cloud-directory",
                        placeholder="/",
                        default="/",
                        drive_provider="115",
                        hint="最终媒体从此目录开始按平台规则分类；默认 / 表示网盘根目录。",
                        cols=6,
                    ),
                ],
            ),
            GroupSpec(
                tab="115",
                title="请求超时",
                icon="mdi-timer-cog-outline",
                hint="仅作用于 115 网盘 API；0 表示该项不限制。",
                fields=[
                    FieldSpec(
                        key="timeout_enabled",
                        label="启用请求超时控制",
                        type="switch",
                        default=True,
                        cols=12,
                    ),
                    FieldSpec(
                        key="timeout_default_connect",
                        label="普通连接超时（秒）",
                        type="number",
                        default=30,
                        min=0,
                        cols=3,
                        show_condition="config.timeout_enabled",
                    ),
                    FieldSpec(
                        key="timeout_default_pool",
                        label="普通连接池超时（秒）",
                        type="number",
                        default=15,
                        min=0,
                        cols=3,
                        show_condition="config.timeout_enabled",
                    ),
                    FieldSpec(
                        key="timeout_default_read",
                        label="普通读取超时（秒）",
                        type="number",
                        default=60,
                        min=0,
                        cols=3,
                        show_condition="config.timeout_enabled",
                    ),
                    FieldSpec(
                        key="timeout_default_write",
                        label="普通写入超时（秒）",
                        type="number",
                        default=60,
                        min=0,
                        cols=3,
                        show_condition="config.timeout_enabled",
                    ),
                    FieldSpec(
                        key="timeout_slow_connect",
                        label="慢操作连接超时（秒）",
                        type="number",
                        default=30,
                        min=0,
                        cols=3,
                        show_condition="config.timeout_enabled",
                    ),
                    FieldSpec(
                        key="timeout_slow_pool",
                        label="慢操作连接池超时（秒）",
                        type="number",
                        default=15,
                        min=0,
                        cols=3,
                        show_condition="config.timeout_enabled",
                    ),
                    FieldSpec(
                        key="timeout_slow_read",
                        label="慢操作读取超时（秒）",
                        type="number",
                        default=300,
                        min=0,
                        cols=3,
                        show_condition="config.timeout_enabled",
                    ),
                    FieldSpec(
                        key="timeout_slow_write",
                        label="慢操作写入超时（秒）",
                        type="number",
                        default=300,
                        min=0,
                        cols=3,
                        show_condition="config.timeout_enabled",
                    ),
                ],
            ),
            GroupSpec(
                tab="115",
                title="网盘驱动",
                icon="mdi-cloud-upload-outline",
                hint=(
                    "115 驱动的全部参数：上传引擎、校验、续传、并发/分片、熔断、"
                    "代理、每日上限、429 退避与限速。115 Cookie 在上方「115账号」"
                    "组配置（扫码或直接填写），驱动与旧栈共用同一份 Cookie，"
                    "这里不再重复放 Cookie 字段。改后重建驱动生效（熔断热更新除外）。"
                ),
                fields=[
                    FieldSpec(
                        key="upload_engine",
                        label="上传引擎",
                        type="select",
                        default="auto",
                        options=[
                            {"title": "自动（p115oss 首选，失败回落 oss2）", "value": "auto"},
                            {"title": "p115oss（只走 p115oss，失败不回落）", "value": "p115oss"},
                            {"title": "oss2（只走 oss2，失败不回落）", "value": "oss2"},
                        ],
                        hint="auto：p115oss 失败自动回落 oss2，单引擎失败即报。",
                        cols=6,
                    ),
                    FieldSpec(
                        key="upload_verify_enabled",
                        label="上传后校验",
                        type="switch",
                        default=True,
                        hint="上传后按大小核对目标文件，有 SHA1 时再按 SHA1。",
                        detail="关闭后上传成功即不再校验。",
                        cols=6,
                    ),
                    FieldSpec(
                        key="upload_verify_retries",
                        label="校验失败重传次数",
                        type="number",
                        default=2,
                        min=1,
                        max=5,
                        hint="校验失败后整文件重传的总次数（含首次），1–5。",
                        cols=6,
                        show_condition="config.upload_verify_enabled",
                    ),
                    FieldSpec(
                        key="upload_resume_enabled",
                        label="断点续传",
                        type="switch",
                        default=True,
                        hint="仅 oss2 路径生效，失败只重传失败分片。",
                        detail="不整体重来；p115oss 路径不受此开关影响。",
                        cols=6,
                    ),
                    FieldSpec(
                        key="cross_transfer_upload_concurrency",
                        label="上传分片并发数",
                        type="number",
                        default=2,
                        min=0,
                        max=16,
                        hint="0=单流顺序（最稳），>0 并发分片，上限 16。",
                        cols=3,
                    ),
                    FieldSpec(
                        key="cross_transfer_upload_partsize_mb",
                        label="上传分片大小（MB）",
                        type="number",
                        default=64,
                        min=5,
                        max=512,
                        hint="5–512，越大建连次数越少，失败重传代价越大。",
                        cols=3,
                    ),
                    FieldSpec(
                        key="cross_transfer_upload_breaker_threshold",
                        label="上传熔断阈值",
                        type="number",
                        default=5,
                        min=1,
                        max=100,
                        hint="连续失败几次后打开熔断器。",
                        cols=3,
                    ),
                    FieldSpec(
                        key="cross_transfer_upload_breaker_cooldown_seconds",
                        label="上传熔断冷却（秒）",
                        type="number",
                        default=300,
                        min=5,
                        max=3600,
                        hint="熔断打开后多久内新上传直接跳过。",
                        cols=3,
                    ),
                    FieldSpec(
                        key="cross_transfer_upload_proxy",
                        label="上传代理地址",
                        type="text",
                        default="",
                        placeholder="http://mihomo:7890",
                        hint="OSS 分片上传走此代理，115 API 直连；留空则直连。",
                        detail="留空时驱动内再回落 MP 全局代理。",
                        cols=6,
                    ),
                    FieldSpec(
                        key="cross_transfer_upload_proxy_username",
                        label="上传代理用户名",
                        type="text",
                        default="",
                        hint="无鉴权可留空。",
                        cols=6,
                    ),
                    FieldSpec(
                        key="cross_transfer_upload_proxy_password",
                        label="上传代理密码",
                        type="password",
                        default="",
                        hint="无鉴权可留空。",
                        cols=6,
                    ),
                    FieldSpec(
                        key="cross_transfer_daily_upload_limit_gb",
                        label="每日真实上传上限（GB）",
                        type="number",
                        default=900,
                        min=1,
                        max=900,
                        hint="防 115 限流/封控；秒传命中 0 字节不计数。",
                        cols=6,
                    ),
                    # #46 driver：429 退避三参数（默认值等于原硬编码：5 秒 /
                    # 2 倍、±20% 抖动、上限 60 秒；唯一事实来源是
                    # core/config.py 的 DRIVER_429_AND_RATE_LIMIT_DEFAULTS，
                    # 这里的字面量改值时两边一起改）+ 上传限速。
                    FieldSpec(
                        key="upload_429_backoff_base_delay",
                        label="429 退避初值（秒）",
                        type="number",
                        default=5.0,
                        min=0.1,
                        max=300,
                        hint="被 115 限流（429）后首次等待秒数，指数翻倍、±20% 抖动。",
                        cols=3,
                    ),
                    FieldSpec(
                        key="upload_429_backoff_factor",
                        label="429 退避倍数",
                        type="number",
                        default=2.0,
                        min=1.0,
                        max=10,
                        hint="429 退避指数底数，1.0–10。",
                        cols=3,
                    ),
                    FieldSpec(
                        key="upload_429_backoff_max_delay",
                        label="429 退避上限（秒）",
                        type="number",
                        default=60.0,
                        min=1,
                        max=3600,
                        hint="429 单次退避最长等待秒数。",
                        cols=3,
                    ),
                    FieldSpec(
                        key="upload_rate_limit",
                        label="上传限速（MB/s）",
                        type="number",
                        default=0,
                        min=0,
                        max=1000,
                        hint="0=关闭；>0 时上传吞吐压到该值，只限 oss2 分片。",
                        detail="p115oss 路径不限速。",
                        cols=3,
                    ),
                    # #46：背压字段唯一来源在此（转存页 fields/transfer.js
                    # 里同键的重复字段已删）；仅 organize_after_upload 开时生效。
                    FieldSpec(
                        key="cross_transfer_backpressure_threshold",
                        label="上传背压阈值",
                        type="number",
                        default=2,
                        min=0,
                        max=10,
                        hint="达该值时暂停新下载，仅 organize_after_upload 开时生效",
                        detail="同时在途的非秒传文件数达到该值时暂停，等上传完成再放行；0=关闭（老行为）。",
                        cols=6,
                    ),
                ],
            ),
        ]

    @classmethod
    def create_client(cls, config: Dict[str, Any], context: Optional[Any] = None) -> Any:
        ctx = context or {}
        cookies = str(config.get("_cookies") or config.get("cookies") or "").strip()
        share_cache_ttl = int(config.get("_search_cache_ttl_minutes") or 30)
        from ...utils.http_client import normalize_proxies
        proxies = normalize_proxies(config.get("_cross_transfer_upload_proxy"))
        return P115ClientManager(
            cookies=cookies,
            share_cache_ttl_minutes=share_cache_ttl,
            proxies=proxies,
            **dict(ctx.get("timeout_kwargs") or {}),
        )

    @classmethod
    def create_provider(
            cls, client: Any, config: Dict[str, Any], context: Optional[Any] = None
    ) -> Any:
        if not client:
            return None
        return create_p115_provider(client, config)
