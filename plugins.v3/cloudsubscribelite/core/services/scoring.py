"""订阅已有资源评分。"""

from app.db import SessionFactory
from app.db.subscribe_oper import SubscribeOper
from app.log import logger
from app.schemas.types import MediaType

from ...core import OwnerDelegator


class SubscriptionScoringService(OwnerDelegator):
    """统一复用同步处理器的整季基线和规则评分。"""

    def _selected_tv_subscribes(self):
        selected_ids = set(self._upgrade_subscribe_ids or [])
        if not selected_ids:
            return []
        with SessionFactory() as db:
            subscribes = SubscribeOper(db=db).list() or []
        return [
            subscribe for subscribe in subscribes
            if subscribe.id in selected_ids and subscribe.type == MediaType.TV.value
        ]

    def _score_subscriptions(self, force: bool) -> dict:
        # 评分依赖已删除的洗版基线（_build_episode_baseline /
        # _read_ep_priority 随 handlers/sync 删除），本批不可用：
        # 明确返回失败，不留会崩的调用路径。调用方 _batch_re_score /
        # _force_re_score 均经此方法，同样返回失败。
        return {
            "success": False,
            "message": "评分依赖已删除的洗版基线，本批不可用",
            "results": [],
        }

    def _batch_re_score(self) -> dict:
        return self._score_subscriptions(force=False)


    def _force_re_score(self) -> dict:
        return self._score_subscriptions(force=True)

