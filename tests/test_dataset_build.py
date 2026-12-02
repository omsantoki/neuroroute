from __future__ import annotations

import json
from collections import Counter

import httpx

from benchmark.datasets import build
from benchmark.datasets.handwritten import handwritten_items


def fake_transport(requests: list[httpx.Request]) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        params = request.url.params
        offset, length = int(params["offset"]), int(params["length"])
        dataset = params["dataset"]
        rows = []
        for i in range(offset, offset + length):
            if "gsm8k" in dataset:
                row = {"question": f"q{i}?", "answer": f"work\n#### {i},000"}
            elif "mbpp" in dataset:
                row = {
                    "task_id": i,
                    "prompt": f"Write f{i}.",
                    "test_list": [f"assert f{i}() == {i}"],
                    "test_imports": [],
                }
            else:
                row = {
                    "question_id": f"t{i}",
                    "question": f"Who is person {i}?",
                    "answer": {"value": f"Name {i}", "aliases": [f"Name {i}", "person"]},
                }
            rows.append({"row_idx": i, "row": row})
        return httpx.Response(200, json={"rows": rows})

    return httpx.MockTransport(handler)


def test_handwritten_ids_are_unique() -> None:
    ids = [item.id for item in handwritten_items()]
    assert len(ids) == len(set(ids))
    media = [item for item in handwritten_items() if item.category in ("image", "audio")]
    assert len(media) == 6 and all(item.attachments for item in media)
    assert not any(item.placeholder for item in media)  # files are committed


def test_build_is_deterministic_cached_and_mixed(tmp_path) -> None:
    requests: list[httpx.Request] = []
    counts = {"factual": 5, "math": 4, "code": 3}
    with httpx.Client(transport=fake_transport(requests)) as client:
        first = build.build_items(7, tmp_path, client, counts)
        made = len(requests)
        second = build.build_items(7, tmp_path, client, counts)
    assert made > 0 and len(requests) == made  # second run used the raw cache
    assert [i.id for i in first] == [i.id for i in second]
    categories = Counter(i.category for i in first)
    assert categories["factual"] == 5 and categories["math"] == 4 and categories["code"] == 3
    assert {"chat", "rag", "reasoning", "image", "audio"} <= set(categories)

    math = next(i for i in first if i.category == "math")
    assert math.expected["value"] % 1000 == 0  # "1,000"-style answers parsed
    code = next(i for i in first if i.category == "code")
    assert "Your code should pass this test" in code.query and code.checker == "code"
    trivia = next(i for i in first if i.category == "factual")
    assert "person" not in trivia.expected["aliases"]  # alias found in the question is dropped


def test_jsonl_round_trip(tmp_path) -> None:
    items = handwritten_items()[:3]
    path = tmp_path / "x.jsonl"
    build.write_jsonl(items, path)
    assert build.load_items(path) == items
    assert all(json.loads(line)["id"] for line in path.read_text().splitlines())


def test_committed_dataset_shape() -> None:
    items = build.load_items()
    assert 240 <= len(items) <= 260
    assert len({i.id for i in items}) == len(items)
    counts = Counter(i.category for i in items)
    easy = counts["chat"] + counts["factual"]
    assert 0.35 <= easy / len(items) <= 0.45
    assert counts["rag"] == 30 and counts["math"] >= 50 and counts["code"] >= 40
