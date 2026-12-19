"""MP 整理轮询器（v1.12.6 C，Phase 4 去掉整理中内存登记表）。

MpOrganizeTracker 轮询 MP 侧的整理状态：先查 MP 整理历史（成功记录、
失败记录），再查 durable 待整理登记（人工复核态），最后查内存整理队列。
移动整理还须核对源身份、回执和云端实际目标。轮询本身不删除文件。

manual_review 归属（Phase 4 第 4 项）：人工复核态只由 MP 侧产生与翻转
（某步骤执行异常后外部结果 unknown、禁止自动重放，需人工在 MP 里处理
后 MP 自己翻转状态）；插件从不写 MP 的 TransferPending 记录，只能把
manual_review 当作待核查信号，继续只读对账，绝不取消或重放 MP 的整理任务。

Phase 4：第 3 项删掉了 ``_MP_ORGANIZING`` 内存登记表——它只是下载页
“整理中”展示用的第二份状态，finalize 漏清就僵尸、重启就丢，与“MP
整理历史是唯一账本”相悖。下载页现在改从持久化 pending 记录推导“整理中”
（带 mp_organize 身份且尚未 moved_at 的项，见 SyncRuntimeService
._serialize_runtime_tasks）；停滞文案写在 pending 项的
mp_organize_status_text 字段上，随后处理批次一起落盘。
"""

from contextlib import contextmanager
import json
import time
from typing import Dict, Iterator, Optional, Tuple

from app.log import logger

#: MP 整理最长等待：上传 1.5 GB 到 115 约 20–45 分钟，还要排队，取 90 分钟。
MP_ORGANIZE_WAIT_TIMEOUT_SECONDS = 90 * 60
#: MP 转移队列连续无进展即判停滞：15 分钟。
MP_ORGANIZE_QUEUE_STALL_SECONDS = 15 * 60
#: 触发后先给 MP 一点启动时间，10 分钟内无队列/历史也不算异常。
MP_ORGANIZE_GRACE_SECONDS = 10 * 60

#: 失败原因截断长度（约 200 字，原样呈现不改写）。
_MP_ORGANIZE_DETAIL_LIMIT = 200


def _truncate_detail(text: str) -> str:
    """失败原因原文截断到约 200 字，不解析、不改写。"""
    text = str(text or "").strip()
    if len(text) <= _MP_ORGANIZE_DETAIL_LIMIT:
        return text
    return text[:_MP_ORGANIZE_DETAIL_LIMIT] + "…"


class MpOrganizeTracker:
    """轮询 MP 整理链，判断一次 MP 整理当前处于什么状态。

    顺序：MP 整理历史 → durable 待整理登记（人工复核）→ 内存整理队列。
    成功只认有效历史回执。人工复核与明确失败分开返回，原因取 last_error 原文。

    :param history_oper: 可注入的整理历史操作对象（测试用 fake）；
        不传时每次 poll 用 SessionFactory 新开会话构造真实 Oper。
    :param pending_oper: 可注入的 durable 待整理登记操作对象；
        不传时每次 poll 用 SessionFactory 新开会话构造真实 Oper。
    :param jobview: 可注入的 MP 整理队列视图（JobManager 实例）；
        不传时每次 poll 用 TransferChain().jobview 懒构造。
    """

    def __init__(
            self,
            history_oper: Optional[object] = None,
            pending_oper: Optional[object] = None,
            jobview: Optional[object] = None,
    ) -> None:
        self._history_oper = history_oper
        self._pending_oper = pending_oper
        self._jobview = jobview

    @contextmanager
    def _history_oper_context(self) -> Iterator[object]:
        """取整理历史 Oper；未注入时用新会话构造，用完即关。"""
        if self._history_oper is not None:
            yield self._history_oper
            return
        from app.db import SessionFactory
        from app.db.transferhistory_oper import TransferHistoryOper

        with SessionFactory() as db:
            yield TransferHistoryOper(db=db)

    @contextmanager
    def _pending_oper_context(self) -> Iterator[object]:
        """取 durable 待整理登记 Oper；未注入时用新会话构造，用完即关。"""
        if self._pending_oper is not None:
            yield self._pending_oper
            return
        from app.db import SessionFactory
        from app.db.oper.transferpending import TransferPendingOper

        with SessionFactory() as db:
            yield TransferPendingOper(db=db)

    def _jobview_instance(self) -> object:
        """取 MP 整理队列视图；未注入时用 TransferChain 懒构造。"""
        if self._jobview is not None:
            return self._jobview
        from app.chain.transfer import TransferChain

        return TransferChain().jobview

    def capture_baseline(self, identity: Dict[str, object]) -> Dict[str, object]:
        """Capture the latest source history IDs before a new external submit."""
        rows = {}
        with self._history_oper_context() as oper:
            for row in (oper.get_by_src(identity["src_path"], identity.get("src_storage") or "local"),
                        oper.get_success_by_src(identity["src_path"], identity.get("src_storage") or "local")):
                if row is None:
                    continue
                row_id = getattr(row, "id", None)
                if not isinstance(row_id, (int, str)) or not str(row_id).isdigit():
                    raise RuntimeError("MP 历史基线身份不可用，尚未提交")
                rows[str(row_id)] = self._history_snapshot(row)
        return {"ids": sorted(rows), "rows": rows, "captured_at": time.time()}

    @staticmethod
    def _history_snapshot(record: object) -> Dict[str, object]:
        return {
            "dest": str(getattr(record, "dest", "") or ""),
            "status": getattr(record, "status", None),
            "date": str(getattr(record, "date", "") or ""),
            "errmsg": str(getattr(record, "errmsg", "") or ""),
        }

    @staticmethod
    def _current_history(record: object, identity: Dict[str, object]) -> bool:
        baseline = identity.get("history_baseline")
        if not isinstance(baseline, dict):
            return True  # Legacy pending records predate the journal.
        row_id = getattr(record, "id", None)
        if not isinstance(row_id, (int, str)) or not str(row_id).isdigit():
            return False
        ids = baseline.get("ids") or []
        if str(row_id) in ids:
            snapshots = baseline.get("rows") or {}
            previous = snapshots.get(str(row_id))
            if isinstance(previous, dict) and previous != MpOrganizeTracker._history_snapshot(record):
                return True
            return False
        # 失败历史被 MP 清理后，不允许更早的成功行重新变成有效回执。
        return (not ids or int(row_id) > max(int(value) for value in ids)) and (
            int(row_id) >= int(identity.get("last_failed_history_id") or 0)
        )

    @staticmethod
    def _success_result(record: object, identity: Dict[str, object]) -> Tuple[str, str, Optional[str]]:
        dest = str(getattr(record, "dest", "") or "").strip()
        if not dest or getattr(record, "origin", None) == "external":
            return ("missing", "MP 尚无本次实际整理回执", None)
        if isinstance(identity.get("history_baseline"), dict):
            targets = [str(value or "").rstrip("/") for value in (
                identity.get("target_dir_candidates") or [identity.get("target_dir")]
            ) if str(value or "").strip()]
            if (dest.endswith("/") or ".." in dest.split("/")
                    or (targets and not any(dest.startswith(target + "/") for target in targets))):
                return ("manual_review", "MP 整理回执目标目录与提交目标不符，请人工核查", None)
            dest_item = getattr(record, "dest_fileitem", None) or {}
            if isinstance(dest_item, str):
                try:
                    dest_item = json.loads(dest_item)
                except (TypeError, ValueError):
                    return ("manual_review", "MP 整理回执目标身份无法读取，请人工核查", None)
            storage = dest_item.get("storage") if isinstance(dest_item, dict) else getattr(dest_item, "storage", None)
            expected = str(identity.get("target_storage") or "")
            if expected and not str(storage or "").strip():
                return ("missing", "MP 整理回执缺少目标存储身份，等待核对", None)
            if storage and expected and identity.get("transfer_type") != "move":
                from ...utils.storage_identity import storage_matches

                if not storage_matches(storage, expected):
                    return ("manual_review", "MP 整理回执目标存储与提交目标不符，请人工核查", None)
        if identity.get("transfer_type") == "move" or "size_upgrade" in identity:
            from .mp_move_cleanup import verify_move

            try:
                identity["move_proof"] = verify_move(record, identity)
            except ValueError as error:
                return ("manual_review", f"移动核验失败：{error}", None)
        return ("succeeded", dest, dest or None)

    def is_running_in_queue(self, identity: Dict[str, object]) -> bool:
        """超过常规等待时间后，仅同路径、同存储的实际运行任务可延长等待。"""
        path = identity.get("src_path")
        if not path:
            return False
        storage = identity.get("src_storage") or "local"
        try:
            for job in self._jobview_instance().list_jobs() or []:
                for task in getattr(job, "tasks", None) or []:
                    source = getattr(task, "fileitem", None)
                    if (getattr(task, "state", None) == "running"
                            and getattr(source, "path", None) == path
                            and getattr(source, "storage", None) == storage):
                        return True
        except Exception as error:
            logger.debug(f"MP 整理运行状态复核失败：{error}", exc_info=True)
        return False

    def poll(
            self, mp_organize: Dict[str, object]
    ) -> Tuple[str, str, Optional[str]]:
        """轮询一次 MP 整理的状态。

        :param mp_organize: trigger_mp_organize 成功时返回的 info
            （至少含 src_path；src_storage 缺省为 local）
        :return: (state, detail, dest_path|None)；state 为 queued /
            running / succeeded / failed / manual_review / missing / unavailable。
            missing 表示缺少有效回执，unavailable 表示查询异常，均不能证明未受理。
            带基线的身份在明确失败时记录 last_failed_history_id，供下次核验使用。
        """
        if (mp_organize or {}).get("transfer_type") == "move":
            status = mp_organize.get("status")
            if status in {"manual_review", "failed"}:
                return status, mp_organize.get("message") or "移动待核查", None
            proof = mp_organize.get("move_proof") or {}
            if (status == "success" and mp_organize.get("local_cleanup") in {"moved", "removed"}
                    and proof.get("path") and proof["path"] == mp_organize.get("dest_path")):
                return "succeeded", proof["path"], proof["path"]
            return "running", "等待移动核验与源文件清理", None
        return self.poll_for_reconcile(mp_organize)

    def poll_for_reconcile(self, mp_organize: Dict[str, object]) -> Tuple[str, str, Optional[str]]:
        """Private to journal for moves. A matching receipt alone cannot publish success."""
        src_path = str((mp_organize or {}).get("src_path") or "").strip()
        src_storage = str((mp_organize or {}).get("src_storage") or "local").strip() or "local"
        if not src_path:
            return ("missing", "MP 整理身份缺少源路径", None)
        try:
            return self._poll_backends(src_path, src_storage, mp_organize)
        except Exception as error:
            logger.debug(f"MP 整理轮询失败：{error}", exc_info=True)
            return ("unavailable", "MP 整理链不可用", None)

    def get_success_downloader(
            self, mp_organize: Dict[str, object]
    ) -> Tuple[bool, Optional[str]]:
        """读 MP 整理历史最新成功行的 downloader（v1.28.2 补发信号）。

        与 :meth:`poll` 查的是同一行（``get_success_by_src`` 按 id
        倒序取最新成功行），两次查询之间行被顶掉的窗口可忽略。
        :return: (found, downloader)；found=False 表示没找到成功行
            （或读失败）——此时无法判断，调用方按未知处理、绝不补发；
            found=True 时 downloader 是该行的原始值：插件这次触发的
            为 ``PLUGIN_TRIGGER_DOWNLOADER``（见 mp_organize.py），
            MP 前台手动整理等外部提交为 None 或其他下载器名。
        """
        src_path = str((mp_organize or {}).get("src_path") or "").strip()
        src_storage = (
            str((mp_organize or {}).get("src_storage") or "local").strip()
            or "local"
        )
        if not src_path:
            return False, None
        try:
            with self._history_oper_context() as history_oper:
                found = history_oper.get_success_by_src(src_path, src_storage)
                if found is None or not self._current_history(found, mp_organize):
                    return False, None
                if isinstance(mp_organize.get("history_baseline"), dict):
                    latest = history_oper.get_by_src(src_path, src_storage)
                    if getattr(found, "status", None) is not True or (
                        latest is not None and int(latest.id) > int(found.id)
                    ):
                        return False, None
                if self._success_result(found, mp_organize)[0] != "succeeded":
                    return False, None
                return True, getattr(found, "downloader", None)
        except Exception as error:
            logger.debug(f"读取 MP 整理历史成功行失败：{error}")
            return False, None

    def _poll_backends(
            self, src_path: str, src_storage: str, identity: Dict[str, object]
    ) -> Tuple[str, str, Optional[str]]:
        """按历史 → 人工复核登记 → 队列的顺序查 MP 侧。"""
        with self._history_oper_context() as history_oper:
            identity.pop("move_proof", None)
            success = history_oper.get_success_by_src(src_path, src_storage)
            record = None
            if isinstance(identity.get("history_baseline"), dict):
                # A newer failed row takes precedence over an earlier success
                # for the same source in this submission window.
                record = history_oper.get_by_src(src_path, src_storage)
                if success is not None and record is not None:
                    if identity.get("transfer_type") == "move" and record.id == success.id:
                        success = record
                    if int(getattr(record, "id", 0) or 0) > int(getattr(success, "id", 0) or 0):
                        success = None
            if success is not None and getattr(success, "status", None) is True and self._current_history(success, identity):
                return self._success_result(success, identity)
            record = record or history_oper.get_by_src(src_path, src_storage)
            if record is not None and self._current_history(record, identity):
                status = getattr(record, "status", None)
                dest = str(getattr(record, "dest", "") or "")
                if status is False:
                    if isinstance(identity.get("history_baseline"), dict):
                        identity["last_failed_history_id"] = int(record.id)
                    errmsg = str(getattr(record, "errmsg", "") or "")
                    detail = (
                        _truncate_detail(errmsg)
                        if errmsg.strip()
                        else "MP 整理失败（未记录原因）"
                    )
                    return ("failed", detail, dest or None)
                if status is True:
                    return self._success_result(record, identity)
        with self._pending_oper_context() as pending_oper:
            pending = pending_oper.get_by_identity(
                storage=src_storage, src_path=src_path
            )
            if pending is not None:
                execution_state = str(
                    getattr(pending, "execution_state", "") or ""
                ).strip()
                if execution_state in {"manual_review", "failed"}:
                    reason = str(getattr(pending, "last_error", "") or "")
                    if execution_state == "manual_review":
                        detail = (
                            _truncate_detail(reason)
                            if reason.strip()
                            else "MP 整理待人工复核"
                        )
                    else:
                        detail = (
                            _truncate_detail(reason)
                            if reason.strip()
                            else "MP 整理失败（未记录原因）"
                        )
                    return ("failed" if execution_state == "manual_review" else execution_state, detail, None)
                if identity.get("history_baseline") is not None and execution_state in {"pending", "queued", "waiting", "retry_wait"}:
                    return ("queued", "MP 整理排队中", None)
                if identity.get("history_baseline") is not None and execution_state in {"running", "submitting", "submitted"}:
                    return ("running", "MP 整理进行中", None)
        jobs = self._jobview_instance().list_jobs() or []
        for job in jobs:
            for task in getattr(job, "tasks", None) or []:
                fileitem = getattr(task, "fileitem", None)
                if fileitem is None:
                    continue
                if str(getattr(fileitem, "path", "") or "") != src_path:
                    continue
                storage = str(getattr(fileitem, "storage", "") or "")
                if storage != src_storage:
                    continue
                state = str(getattr(task, "state", "") or "").strip()
                if state == "waiting":
                    return ("queued", "MP 整理排队中", None)
                if state == "failed":
                    return ("failed", "MP 整理失败（队列任务已失败）", None)
                if state == "manual_review":
                    return ("failed", "MP 整理待人工复核", None)
                # running / completed / 未知态：MP 手里还有这个任务，
                # 历史尚未结算，按进行中处理，等下一轮再看历史。
                return ("running", "MP 整理进行中", None)
        return ("missing", "MP 整理队列与历史中均无记录", None)
