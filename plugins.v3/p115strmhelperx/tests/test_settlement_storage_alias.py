"""Settlement storage-alias fallback regression tests."""

from types import SimpleNamespace
from unittest import TestCase, main

from helper.transfer.storage_alias import (
    find_prior_success,
    resolve_staged_history,
    storage_candidates,
)


class FakeStaging:
    def __init__(self, rows):
        self.rows = rows

    def get_success_by_src(self, path, storage):
        return self.rows.get((path, storage))


class TestStorageCandidates(TestCase):
    def test_id_resolves_to_display_name_and_type(self):
        conf = SimpleNamespace(id="storage-d4c0d2", name="115网盘Plus", type="115网盘Plus")
        refs = storage_candidates("storage-d4c0d2", resolver=lambda _: conf)
        self.assertEqual(refs, ["storage-d4c0d2", "115网盘Plus"])

    def test_resolver_failure_keeps_original(self):
        def boom(_):
            raise RuntimeError("no host")

        self.assertEqual(storage_candidates("storage-x", resolver=boom), ["storage-x"])


class TestPriorLookup(TestCase):
    def setUp(self):
        self.source = SimpleNamespace(path="/转存/剧/S01E01.mkv", storage="storage-d4c0d2")
        self.prior = SimpleNamespace(dest="/媒体库/剧/S01E01.mkv")

    def test_finds_prior_keyed_by_display_name(self):
        staging = FakeStaging({(self.source.path, "115网盘Plus"): self.prior})
        found = find_prior_success(
            staging,
            self.source,
            candidates=["storage-d4c0d2", "115网盘Plus"],
        )
        self.assertIs(found, self.prior)

    def test_returns_none_when_nothing_matches(self):
        staging = FakeStaging({})
        self.assertIsNone(
            find_prior_success(staging, self.source, candidates=["storage-d4c0d2"])
        )


class TestResolveStagedHistory(TestCase):
    def setUp(self):
        self.source = SimpleNamespace(path="/转存/剧/S01E01.mkv", storage="storage-d4c0d2")
        self.prior = SimpleNamespace(dest="/媒体库/剧/S01E01.mkv")

    def test_none_falls_back_to_alias_prior(self):
        staging = FakeStaging({(self.source.path, "115网盘Plus"): self.prior})
        history = resolve_staged_history(
            lambda _staging: None,
            staging,
            self.source,
            candidates=["storage-d4c0d2", "115网盘Plus"],
        )
        self.assertIs(history, self.prior)

    def test_normal_history_is_preserved(self):
        normal = SimpleNamespace(id=42, dest="/媒体库/新路径.mkv")
        history = resolve_staged_history(lambda _staging: normal, FakeStaging({}), self.source)
        self.assertIs(history, normal)


if __name__ == "__main__":
    main()
