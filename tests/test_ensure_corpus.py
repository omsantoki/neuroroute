from __future__ import annotations

from types import SimpleNamespace

from scripts import ensure_corpus
from scripts.ensure_corpus import ensure
from tests.fakes import FakeEmbedder
from tests.test_rag import FakeQdrant


class CountingQdrant(FakeQdrant):
    async def count(self, name, exact=True):
        return SimpleNamespace(count=len(self.collections.get(name, {})))


def write_page(directory, name="forms.md", text="# Forms\n\nInstall python-multipart."):
    directory.mkdir(parents=True, exist_ok=True)
    (directory / name).write_text(text)


async def test_empty_collection_is_ingested_from_disk(tmp_path) -> None:
    write_page(tmp_path)
    client = CountingQdrant()
    message = await ensure(client, FakeEmbedder(), "docs", tmp_path)
    assert message.startswith("ingested 1 chunks") and len(client.collections["docs"]) == 1


async def test_filled_collection_is_left_alone(tmp_path) -> None:
    write_page(tmp_path)
    client = CountingQdrant()
    await ensure(client, FakeEmbedder(), "docs", tmp_path)
    embedder = FakeEmbedder()
    message = await ensure(client, embedder, "docs", tmp_path)
    assert "already has 1 chunks" in message and embedder.calls == 0


async def test_missing_corpus_is_downloaded(tmp_path) -> None:
    corpus = tmp_path / "corpus"

    def download(directory):
        write_page(directory, "cors.md", "# CORS\n\nallow_credentials defaults to False.")
        return 1

    message = await ensure(CountingQdrant(), FakeEmbedder(), "docs", corpus, download)
    assert message.startswith("ingested 1 chunks")


async def test_no_corpus_and_no_download(tmp_path) -> None:
    message = await ensure(CountingQdrant(), FakeEmbedder(), "docs", tmp_path / "none")
    assert "retrieval stays empty" in message


def test_main_never_raises(monkeypatch, capsys) -> None:
    async def broken() -> None:
        raise ConnectionError("qdrant down")

    monkeypatch.setattr(ensure_corpus, "_main", broken)
    ensure_corpus.main()
    assert "corpus not loaded (ConnectionError: qdrant down)" in capsys.readouterr().out


async def test_wait_for_qdrant_retries_until_up() -> None:
    from scripts.ensure_corpus import wait_for_qdrant

    class SlowStart:
        calls = 0

        async def get_collections(self):
            self.calls += 1
            if self.calls < 3:
                raise ConnectionError("not yet")
            return []

    client = SlowStart()
    await wait_for_qdrant(client, attempts=5, delay_s=0)
    assert client.calls == 3
