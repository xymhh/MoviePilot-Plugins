"""插件核心基础能力。"""

from ..notify.templates import render_template, resolve_template

from .cloud import (
    CloudDriveCapability,
    CloudDriveCapabilityError,
    CloudDrivePolicy,
    CloudFile,
    CloudDriveProvider,
    CloudDriveRegistry,
    DirectoryListing,
    DirectoryLookup,
)
from ..domain.delegation import OwnerDelegator, get_component, resolve_component
from .scraper import MediaScraper
# P2 第 0 步：搜索类型与配置形状已下移到 domain，本包只留重导出。
from ..domain.search import (
    SEARCH_CIRCUIT_BREAKER,
    SearchCandidate,
    SearchCapability,
    SearchCapabilityError,
    SearchCircuitBreaker,
    SearchPolicy,
    SearchProvider,
    SearchQuery,
    SearchRegistry,
    format_search_label,
    format_search_log_prefix,
    normalize_search_candidate,
)
from .drive_manager import CloudDriveManager
from ..domain.definitions import DriverDefinition, FieldSpec, GroupSpec, SearchSourceDefinition

__all__ = [
    "render_template",
    "resolve_template",
    "DriverDefinition",
    "FieldSpec",
    "GroupSpec",
    "SearchSourceDefinition",
    "CloudDriveManager",
    "OwnerDelegator",
    "CloudDriveCapability",
    "CloudDriveCapabilityError",
    "CloudDrivePolicy",
    "CloudFile",
    "CloudDriveProvider",
    "CloudDriveRegistry",
    "DirectoryListing",
    "DirectoryLookup",
    "MediaScraper",
    "SearchCandidate",
    "SearchCapability",
    "SearchCapabilityError",
    "SearchCircuitBreaker",
    "SEARCH_CIRCUIT_BREAKER",
    "SearchPolicy",
    "SearchProvider",
    "SearchQuery",
    "SearchRegistry",
    "format_search_label",
    "format_search_log_prefix",
    "normalize_search_candidate",
    "get_component",
    "resolve_component",
]
