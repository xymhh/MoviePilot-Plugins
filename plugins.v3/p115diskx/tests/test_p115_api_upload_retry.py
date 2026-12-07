"""
P115Api.upload 分片上传超时与重试回归测试

覆盖本次 3.0.5 补丁：
1. OSS Bucket 创建时带上数据面超时（默认 300 秒，不再是 oss2 默认 60 秒），
   且超时值跟随 P115Api 的 oss_timeout 配置；
2. 分片上传遇到网络错误（oss2 RequestError，如超时、断连）时退避重试同一分片，
   重试前把文件指针复位到分片起点，上传内容不被写坏；
3. 网络错误重试 3 次仍失败时中止整个分片上传并返回 None；
4. 原有的 token 过期（ServerError InvalidAccessKeyId）刷新重试逻辑不受影响。
"""

import importlib
import os
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from oss2.exceptions import RequestError as OssRequestError, ServerError


def _stub_app_modules():
    """桩掉 p115_api 依赖的 MoviePilot 核心模块（只留 oss2/p115client 用真的）。"""
    app = ModuleType("app")
    app.__path__ = []
    sys.modules.setdefault("app", app)

    chain = ModuleType("app.chain")
    chain.__path__ = []
    sys.modules.setdefault("app.chain", chain)
    storage_mod = ModuleType("app.chain.storage")
    storage_mod.StorageChain = Mock
    sys.modules.setdefault("app.chain.storage", storage_mod)

    modules = ModuleType("app.modules")
    modules.__path__ = []
    sys.modules.setdefault("app.modules", modules)
    filemanager = ModuleType("app.modules.filemanager")
    filemanager.__path__ = []
    sys.modules.setdefault("app.modules.filemanager", filemanager)
    storages = ModuleType("app.modules.filemanager.storages")
    storages.transfer_process = lambda path: (lambda progress: None)
    sys.modules.setdefault("app.modules.filemanager.storages", storages)

    schemas = ModuleType("app.schemas")

    class FileItem:
        def __init__(self, path=None, fileid=None, name=None):
            self.path = path
            self.fileid = fileid
            self.name = name

    schemas.FileItem = FileItem
    schemas.StorageUsage = Mock
    sys.modules.setdefault("app.schemas", schemas)
    schemas_exc = ModuleType("app.schemas.exception")
    schemas_exc.StorageQueryError = type("StorageQueryError", (Exception,), {})
    sys.modules.setdefault("app.schemas.exception", schemas_exc)

    sdk = ModuleType("app.sdk")
    sdk.__path__ = []
    sys.modules.setdefault("app.sdk", sdk)
    config = ModuleType("app.sdk.config")
    config.global_vars = SimpleNamespace(is_transfer_stopped=lambda path: False)
    config.settings = Mock()
    sys.modules.setdefault("app.sdk.config", config)
    cache_mod = ModuleType("app.sdk.cache")
    cache_mod.TTLCache = Mock
    sys.modules.setdefault("app.sdk.cache", cache_mod)
    logging_mod = ModuleType("app.sdk.logging")
    logging_mod.logger = Mock()
    sys.modules.setdefault("app.sdk.logging", logging_mod)


def _load_api_module():
    """按 MoviePilot 插件包路径加载 p115_api 模块。"""
    _stub_app_modules()
    plugin_root = Path(__file__).resolve().parent.parent
    package_name = "app.plugins.p115diskx"
    package = ModuleType(package_name)
    package.__path__ = [str(plugin_root)]
    sys.modules[package_name] = package
    module_name = "app.plugins.p115diskx.p115_api"
    sys.modules.pop(module_name, None)
    return importlib.import_module(module_name)


class FakeBucket:
    """模拟 oss2 Bucket：记录超时参数，按剧本让分片上传失败或成功。"""

    def __init__(self, auth, endpoint, bucket_name, connect_timeout=None, **kwargs):
        self.auth = auth
        self.endpoint = endpoint
        self.bucket_name = bucket_name
        self.connect_timeout = connect_timeout
        self.upload_part_calls = []
        self.resp_reads = []
        self.aborted = []
        self.completed = []
        self.init_params = None
        # 顺序模式（init 时 params 含 "sequential"）下下一个期望的分片号；
        # 非顺序模式为 None（分片可乱序上传，与真实 OSS 行为一致）。
        # 3.0.7 的教训：顺序模式 + 并发分片 → OSS 报 400 PartNotSequential，
        # 所以假桶必须按真实 OSS 的规则校验顺序，否则并发测试全过、真机全失败。
        self._sequential_next_part = None
        # part_number -> 剩余失败次数
        self.failures = {}

    def fail_part(self, part_number, times, exc_factory):
        self.failures[part_number] = [times, exc_factory]

    def init_multipart_upload(self, object_name, params=None):
        self.init_params = params
        if params and "sequential" in params:
            self._sequential_next_part = 1
        return SimpleNamespace(upload_id="test-upload-id")

    def upload_part(self, object_name, upload_id, part_number, data=None):
        chunk = b""
        while True:
            piece = data.read(1024 * 1024)
            if not piece:
                break
            chunk += piece
        self.upload_part_calls.append((part_number, chunk))
        # 顺序模式：分片必须按号递增上传，否则 OSS 报 PartNotSequential
        if self._sequential_next_part is not None:
            if part_number != self._sequential_next_part:
                raise ServerError(
                    400,
                    {},
                    "",
                    {
                        "Code": "PartNotSequential",
                        "Message": "For sequential multipart upload, you must upload or complete parts with sequential part number.",
                    },
                )
            self._sequential_next_part = part_number + 1
        script = self.failures.get(part_number)
        if script and script[0] > 0:
            script[0] -= 1
            raise script[1]()
        # 模拟 oss2 PutObjectResult：.resp.read() 用于把连接放回池里复用；
        # 3.0.9 的修复就是每片传完调一次 resp.read()，这里记录调用以便断言。
        resp = SimpleNamespace(read=lambda: self.resp_reads.append(part_number))
        return SimpleNamespace(etag=f"etag-{part_number}", resp=resp)

    def abort_multipart_upload(self, object_name, upload_id):
        self.aborted.append((object_name, upload_id))

    def complete_multipart_upload(self, object_name, upload_id, parts, headers=None):
        self.completed.append((object_name, upload_id, parts))
        return SimpleNamespace(status=200)


def _token_tuple():
    return (
        "https://oss-cn-shenzhen.aliyuncs.com",
        "fake-ak",
        "fake-sk",
        "fake-token",
        datetime.now(timezone.utc) + timedelta(hours=1),
    )


class TestUploadRetry(TestCase):
    """upload() 分片上传超时与重试"""

    def setUp(self):
        self.module = _load_api_module()
        handle, self.path = tempfile.mkstemp(suffix=".bin")
        os.close(handle)
        self.file = Path(self.path)
        # 25 MB：按 10 MB 分片为 10 + 10 + 5 MB，共 3 个分片
        self.file.write_bytes(bytes(range(256)) * (25 * 1024 * 1024 // 256))
        self.bucket = FakeBucket(None, "", "")
        self.api = object.__new__(self.module.P115Api)
        self.api.client = Mock()
        self.api._disk_name = "115网盘Plus"
        self.api._oss_timeout = 300
        self.api._id_cache = Mock()
        self.api._id_cache.get_id_by_dir.return_value = None
        self.api._id_item_cache = Mock()
        self.api._is_token_expiring = lambda expiration, threshold_minutes=5: False

    def tearDown(self):
        self.file.unlink(missing_ok=True)

    def _run_upload(self):
        target_dir = self.module.FileItem(path="/转存", fileid=1, name="转存")
        target_item = self.module.FileItem(
            path="/转存/test.bin", fileid=999, name="test.bin"
        )
        init_resp = {
            "state": True,
            "reuse": False,
            "bucket": "test-bucket",
            "object": "test-object",
            "callback": {"callback": "cb", "callback_var": "cb-var"},
        }
        self.api.client.upload_file_init.return_value = init_resp
        with (
            patch.object(self.module, "Bucket", side_effect=self._make_bucket),
            patch.object(self.module, "check_response", return_value=None),
            patch.object(self.api, "get_folder", return_value=target_dir),
            patch.object(self.api, "_sha1_with_cache", return_value="deadbeef"),
            patch.object(self.api, "_get_oss_token", return_value=_token_tuple()),
            patch.object(self.api, "get_item", return_value=target_item),
            patch.object(self.module, "sleep", return_value=None),
        ):
            return self.api.upload(target_dir, self.file, new_name="test.bin")

    def _make_bucket(self, auth, endpoint, bucket_name, connect_timeout=None, **kwargs):
        self.bucket.auth = auth
        self.bucket.endpoint = endpoint
        self.bucket.bucket_name = bucket_name
        self.bucket.connect_timeout = connect_timeout
        return self.bucket

    def test_bucket_created_with_configured_timeout(self):
        """Bucket 创建时带上配置的超时，不再是 oss2 默认 60 秒"""
        self.assertEqual(self._run_upload().fileid, 999)
        self.assertEqual(self.bucket.connect_timeout, 300)

        self.api._oss_timeout = 123
        self.bucket = FakeBucket(None, "", "")
        self.assertEqual(self._run_upload().fileid, 999)
        self.assertEqual(self.bucket.connect_timeout, 123)

    def test_upload_part_request_error_retried_then_succeeds(self):
        """分片遇网络错误重试两次后成功，内容不被写坏"""
        self.bucket.fail_part(
            2, 2, lambda: OssRequestError(Exception("mock read timeout"))
        )
        result = self._run_upload()
        self.assertIsNotNone(result)
        self.assertEqual(result.fileid, 999)
        # 分片 1 一次，分片 2 三次（两次失败一次成功），分片 3 一次
        self.assertEqual(len(self.bucket.upload_part_calls), 5)
        part2_attempts = [
            chunk for number, chunk in self.bucket.upload_part_calls if number == 2
        ]
        self.assertEqual(len(part2_attempts), 3)
        # 三次尝试读到的都是同一段内容：重试前文件指针已复位
        self.assertEqual(part2_attempts[0], part2_attempts[1])
        self.assertEqual(part2_attempts[1], part2_attempts[2])
        # 全部上传内容拼起来等于原文件（每分片取最后一次成功尝试）
        final_parts = {}
        for number, chunk in self.bucket.upload_part_calls:
            final_parts[number] = chunk
        uploaded = b"".join(final_parts[n] for n in sorted(final_parts))
        self.assertEqual(uploaded, self.file.read_bytes())
        self.assertEqual(len(self.bucket.aborted), 0)
        self.assertEqual(len(self.bucket.completed), 1)

    def test_upload_part_request_error_exhausted_aborts(self):
        """分片网络错误重试 3 次仍失败：中止整个上传并返回 None"""
        self.bucket.fail_part(
            1, 3, lambda: OssRequestError(Exception("mock read timeout"))
        )
        result = self._run_upload()
        self.assertIsNone(result)
        self.assertEqual(len(self.bucket.upload_part_calls), 3)
        self.assertEqual(len(self.bucket.aborted), 1)
        self.assertEqual(len(self.bucket.completed), 0)

    def test_token_expiry_retry_still_works(self):
        """原有的 token 过期刷新重试逻辑不受影响"""
        self.bucket.fail_part(
            1,
            1,
            lambda: ServerError(
                403, {}, "", {"Code": "InvalidAccessKeyId", "Message": "expired"}
            ),
        )
        result = self._run_upload()
        self.assertIsNotNone(result)
        self.assertEqual(result.fileid, 999)
        self.assertEqual(len(self.bucket.aborted), 0)
        self.assertEqual(len(self.bucket.completed), 1)
