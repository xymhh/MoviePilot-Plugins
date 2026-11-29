"""
P115DiskX 3.0.7 分片并发上传回归测试

覆盖：
1. 并发度 2 时 3 个分片并行上传，全部成功且 complete 收到按分片号
   排好序的 parts，拼起来的内容等于原文件；
2. 并发度 0 或 1 时退回逐个上传的老路径（分片按 1、2、3 顺序上传）；
3. 任一片永久失败时取消其余分片、中止整个上传并返回 None；
4. 并发路径下 token 过期（InvalidAccessKeyId）由该片在锁内刷新后重试，
   上传仍能成功；
5. P115Api.__init__ 接收 upload_concurrency 并夹取到 0-16，非法值回落到 2。
"""

import os
import sys
import tempfile
from pathlib import Path
from unittest import TestCase
from unittest.mock import Mock, patch

from oss2.exceptions import RequestError as OssRequestError, ServerError

from test_p115_api_upload_retry import (
    FakeBucket,
    _load_api_module,
    _token_tuple,
)


class TestUploadConcurrency(TestCase):
    """upload() 分片并发上传"""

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
        self.api._upload_concurrency = 2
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

    def test_concurrent_upload_all_parts_and_sorted_complete(self):
        """2 路并发：3 个分片都传完，complete 收到排好序的 parts，内容无损"""
        result = self._run_upload()
        self.assertIsNotNone(result)
        self.assertEqual(result.fileid, 999)
        # 3 个分片各传一次（顺序不固定）
        self.assertEqual(
            sorted(n for n, _ in self.bucket.upload_part_calls), [1, 2, 3]
        )
        # complete 收到按分片号排好序的 parts
        self.assertEqual(len(self.bucket.completed), 1)
        parts = self.bucket.completed[0][2]
        self.assertEqual([p.part_number for p in parts], [1, 2, 3])
        self.assertEqual([p.etag for p in parts], ["etag-1", "etag-2", "etag-3"])
        # 全部上传内容拼起来等于原文件（每分片取最后一次成功尝试）
        final_parts = {}
        for number, chunk in self.bucket.upload_part_calls:
            final_parts[number] = chunk
        uploaded = b"".join(final_parts[n] for n in sorted(final_parts))
        self.assertEqual(uploaded, self.file.read_bytes())
        self.assertEqual(len(self.bucket.aborted), 0)

    def test_concurrency_one_falls_back_to_sequential(self):
        """并发度 1：退回逐个上传，分片按 1、2、3 顺序上传"""
        self.api._upload_concurrency = 1
        result = self._run_upload()
        self.assertIsNotNone(result)
        self.assertEqual(
            [n for n, _ in self.bucket.upload_part_calls], [1, 2, 3]
        )
        self.assertEqual(len(self.bucket.completed), 1)

    def test_concurrency_zero_falls_back_to_sequential(self):
        """并发度 0：退回逐个上传，分片按 1、2、3 顺序上传"""
        self.api._upload_concurrency = 0
        result = self._run_upload()
        self.assertIsNotNone(result)
        self.assertEqual(
            [n for n, _ in self.bucket.upload_part_calls], [1, 2, 3]
        )
        self.assertEqual(len(self.bucket.completed), 1)

    def test_concurrent_first_error_aborts_whole_upload(self):
        """分片 2 永久失败：取消其余分片、中止上传、返回 None、不 complete"""
        self.bucket.fail_part(
            2, 3, lambda: OssRequestError(Exception("mock read timeout"))
        )
        result = self._run_upload()
        self.assertIsNone(result)
        # 分片 2 自己的重试循环跑满 3 次
        part2_attempts = [
            chunk for number, chunk in self.bucket.upload_part_calls if number == 2
        ]
        self.assertEqual(len(part2_attempts), 3)
        self.assertEqual(len(self.bucket.aborted), 1)
        self.assertEqual(len(self.bucket.completed), 0)

    def test_concurrent_token_expiry_refreshes_and_succeeds(self):
        """并发路径下分片 1 遇 token 过期：刷新后重试，上传仍成功"""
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

    def test_init_stores_upload_concurrency(self):
        """__init__ 接收 upload_concurrency：正常值保存，越界夹取，非法值回落 2"""
        api = object.__new__(self.module.P115Api)
        self.module.P115Api.__init__(
            api, client=Mock(), disk_name="115网盘Plus", upload_concurrency=4
        )
        self.assertEqual(api._upload_concurrency, 4)

        self.module.P115Api.__init__(
            api, client=Mock(), disk_name="115网盘Plus", upload_concurrency=99
        )
        self.assertEqual(api._upload_concurrency, 16)

        self.module.P115Api.__init__(
            api, client=Mock(), disk_name="115网盘Plus", upload_concurrency=0
        )
        self.assertEqual(api._upload_concurrency, 0)

        self.module.P115Api.__init__(
            api, client=Mock(), disk_name="115网盘Plus", upload_concurrency="abc"
        )
        self.assertEqual(api._upload_concurrency, 2)

    def test_sequential_mode_rejects_out_of_order_part(self):
        """顺序模式的 OSS 规则（3.0.7 的教训）：分片必须按号递增上传，
        乱序到达即报 400 PartNotSequential；按顺序上传则通过。
        直接测假桶的校验逻辑（不定线程调度，故不用并发路径测它）。"""
        import io

        bucket = FakeBucket(None, "", "")
        bucket.init_multipart_upload(
            "obj", params={"encoding-type": "url", "sequential": ""}
        )
        data = io.BytesIO(b"x" * 1024)
        with self.assertRaises(ServerError) as ctx:
            bucket.upload_part("obj", "id", 2, data=data)
        self.assertEqual(ctx.exception.code, "PartNotSequential")
        # 按顺序上传则通过
        bucket.upload_part("obj", "id", 1, data=io.BytesIO(b"x" * 1024))
        bucket.upload_part("obj", "id", 2, data=io.BytesIO(b"x" * 1024))
        bucket.upload_part("obj", "id", 3, data=io.BytesIO(b"x" * 1024))

    def test_upload_does_not_request_sequential_mode(self):
        """3.0.8 根治：并发上传不再请求顺序模式（否则 PartNotSequential），
        init 参数里没有 sequential。"""
        result = self._run_upload()
        self.assertIsNotNone(result)
        self.assertNotIn("sequential", self.bucket.init_params or {})

    def test_runner_raises_first_error(self):
        """_run_parts_concurrently：任一任务失败即抛出首个异常"""

        def worker(job):
            if job == 2:
                raise RuntimeError("part 2 failed")
            return job

        with self.assertRaises(RuntimeError):
            self.module.P115Api._run_parts_concurrently(
                [1, 2, 3], worker, workers=2
            )
        self.assertEqual(
            sorted(self.module.P115Api._run_parts_concurrently(
                [1, 2, 3], lambda job: job, workers=2
            )),
            [1, 2, 3],
        )

    def test_each_part_drains_response_to_reuse_connection(self):
        """3.0.9：每片传完都读掉响应，把连接放回池里复用。

        oss2 只有响应带 Content-Length: 0 时才放回连接；不读响应时每片
        都新建连接（一个连接只传 10.5 MB 就关）。断言并发与顺序两路
        每片成功后都调了一次 resp.read()。
        """
        # 并发 2 路：3 个分片
        result = self._run_upload()
        self.assertIsNotNone(result)
        self.assertEqual(sorted(self.bucket.resp_reads), [1, 2, 3])
        # 顺序 1 路：同样 3 个分片，每片都读响应
        self.api._upload_concurrency = 1
        self.bucket = FakeBucket(None, "", "")
        result = self._run_upload()
        self.assertIsNotNone(result)
        self.assertEqual(sorted(self.bucket.resp_reads), [1, 2, 3])
