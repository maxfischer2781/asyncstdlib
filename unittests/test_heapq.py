import heapq

import platform
import pytest
import random

import asyncstdlib as a

from .utility import sync, asyncify, awaitify

MERGE_SAMPLES: "list[list[list[float]]]" = [
    # pre-sorted
    [[1, 2], [3, 4]],
    [[1, 2, 3], [4, 5, 6], [7, 8, 9]],
    # ragged and shuffled
    [[1, 4, 7], [2, 5, 8], [3, 6, 9]],
    [[1], [2, 3], [4, 5, 6], [7, 8, 9]],
    [[1], [2, 4, 6], [3], [5, 7, 8, 9]],
    # duplication
    [[1, 2], [1, 2]],
    [[1, 2, 3, 4] for _ in range(3)],
    [[-4, -3, -2, 1, 2, 3, 4] for _ in range(3)],
    # random input
    [sorted(random.random() for _ in range(5)) for _ in range(5)],
    # degenerate cases
    [[], []],
    [[]],
]


@pytest.mark.parametrize("samples", MERGE_SAMPLES)
@pytest.mark.parametrize("reverse", [False, True])
@sync
async def test_merge_stdlib(samples: "list[list[float]]", reverse: bool) -> None:
    """Compare `heapq.merge` against stdlib implementation"""
    samples = samples if not reverse else [sample[::-1] for sample in samples]
    assert list(heapq.merge(*samples, reverse=reverse)) == [
        item async for item in a.merge(*map(asyncify, samples), reverse=reverse)
    ]


@pytest.mark.parametrize("samples", MERGE_SAMPLES)
@pytest.mark.parametrize("reverse", [False, True])
@sync
async def test_merge_stdlib_key(samples: "list[list[float]]", reverse: bool) -> None:
    """Compare `heapq.merge` with key against stdlib implementation"""
    # use a key that reverses the result => must reverse input
    samples = samples if reverse else [sample[::-1] for sample in samples]
    assert list(heapq.merge(*samples, key=lambda x: -x, reverse=reverse)) == [
        item
        async for item in a.merge(
            *map(asyncify, samples), key=awaitify(lambda x: -x), reverse=reverse
        )
    ]


PAIR_MERGE_SAMPLES: "list[list[list[tuple[float, int | str]]]]" = [
    [[(1, "first"), (2, "first")], [(1, "second"), (2, "second")]],
    [[(0, "first"), (1, "first")], [(1, "second"), (2, "second")]],
    [[(1, "first"), (2, "first")], [(0, "second"), (1, "second")]],
    [[(val, idx) for val in range(5)] for idx in range(3)],
    [[(val - idx, idx) for val in range(5)] for idx in range(3)],
    [[(val + idx, idx) for val in range(5)] for idx in range(3)],
]


@pytest.mark.parametrize("samples", PAIR_MERGE_SAMPLES)
@pytest.mark.parametrize("reverse", [False, True])
@sync
async def test_merge_stdlib_pairs(
    samples: "list[list[tuple[float, int]]]", reverse: bool
) -> None:
    """Compare `heapq.merge` with (key, tag) pairs against stdlib implementation"""

    def key(pair: "tuple[float, int]") -> float:
        return pair[0]

    samples = samples if not reverse else [sample[::-1] for sample in samples]
    assert list(heapq.merge(*samples, key=key, reverse=reverse)) == await a.list(
        a.merge(*map(asyncify, samples), key=awaitify(key), reverse=reverse)
    )


@pytest.mark.parametrize("reverse", [False, True])
@pytest.mark.parametrize("async_key", [False, True])
@sync
async def test_merge_lt_only_keys(reverse: bool, async_key: bool) -> None:
    """Ordering-equivalent keys preserve the source order without custom equality."""

    class Key:
        def __init__(self, value: int) -> None:
            self.value = value

        def __lt__(self, other: "Key") -> bool:
            return self.value < other.value

    def key(item: "tuple[int, str]") -> Key:
        return Key(item[0])

    samples = [
        [(1, "first"), (1, "first again"), (2, "first")],
        [(1, "second"), (2, "second")],
        [(1, "third"), (2, "third")],
    ]
    samples = [
        sorted(sample, key=lambda item: item[0], reverse=reverse) for sample in samples
    ]
    expected = sorted(
        (item for sample in samples for item in sample),
        key=lambda item: item[0],
        reverse=reverse,
    )
    assert expected == await a.list(
        a.merge(
            *map(asyncify, samples),
            key=awaitify(key) if async_key else key,
            reverse=reverse,
        )
    )


@sync
async def test_merge_shared_key() -> None:
    """Shared keys do not require less-than comparisons to resolve ties."""
    key = object()
    assert [1, 2, 3, 4] == await a.list(a.merge([1, 2], [3, 4], key=lambda item: key))


@pytest.mark.parametrize("custom_first", [False, True])
@sync
async def test_merge_mixed_equality(custom_first: bool) -> None:
    """Explicit equality is respected on either side of a key comparison."""

    class Key:
        def __lt__(self, other: "Key") -> bool:
            return False

    class CustomEquality(Key):
        def __eq__(self, other: object) -> bool:
            raise RuntimeError("key equality failed")

    sources = [[Key()], [CustomEquality()]]
    if custom_first:
        sources.reverse()
    with pytest.raises(RuntimeError, match="key equality failed"):
        await a.list(a.merge(*sources))


# Technically, merge requires pre-sorted input which excludes unorder'able items
# Practically, `float` includes `nan` and data includes `float`
NAN_MERGE_SAMPLES: "list[list[list[float]]]" = [
    [[1, 2, float("nan")], [1, 2, float("nan")]],
    [[1, float("nan"), 2], [1, float("nan"), 2]],
    [[float("nan"), 1, 2], [float("nan"), 1, 2]],
]


@pytest.mark.skipif(
    platform.python_implementation() != "CPython",
    reason="heapq.merge for unordered items is specific to CPython",
)
@pytest.mark.parametrize("samples", NAN_MERGE_SAMPLES)
@pytest.mark.parametrize("reverse", [False, True])
@sync
async def test_merge_unordered(samples: "list[list[float]]", reverse: bool) -> None:
    r"""Compare `heapq.merge` against stdlib implementation given `nan`\ s"""
    samples = samples if not reverse else [sample[::-1] for sample in samples]
    assert pytest.approx(list(heapq.merge(*samples, reverse=reverse)), nan_ok=True) == [
        item async for item in a.merge(*map(asyncify, samples), reverse=reverse)
    ]


MINMAX_SAMPLES = [
    [0, 3, 1, 4, 2, 5],
    [0, -3, 1, -4, -2, 5],
    # [i * 1.1 for i in range(20)],
    # [random.randint(-5, 5) in range(20)],
    # [i * i if i % 3 else -i * i for i in range(2000)],
]


@pytest.mark.parametrize("sample", MINMAX_SAMPLES)
@pytest.mark.parametrize("n", [0, 1, 2, 10, 100, 400, 999, 1000, 1100])
@sync
async def test_nsmallest_stdlib(sample, n):
    assert heapq.nsmallest(n, sample) == await a.nsmallest(asyncify(sample), n)


@pytest.mark.parametrize("sample", MINMAX_SAMPLES)
@pytest.mark.parametrize("n", [0, 1, 2, 10, 100, 400, 999, 1000, 1100])
@sync
async def test_nlargest_stdlib(sample, n):
    assert heapq.nlargest(n, sample) == await a.nlargest(asyncify(sample), n)


@pytest.mark.parametrize("sample", MINMAX_SAMPLES)
@pytest.mark.parametrize("n", [0, 1, 2, 10, 100, 400, 999, 1000, 1100])
@sync
async def test_nsmallest_stdlib_key(sample, n):
    assert heapq.nsmallest(n, sample, key=lambda x: -x) == await a.nsmallest(
        asyncify(sample), n, key=lambda x: -x
    )


@pytest.mark.parametrize("sample", MINMAX_SAMPLES)
@pytest.mark.parametrize("n", [0, 1, 2, 10, 100, 400, 999, 1000, 1100])
@sync
async def test_nlargest_stdlib_key(sample, n):
    assert heapq.nlargest(n, sample, key=lambda x: -x) == await a.nlargest(
        asyncify(sample), n, key=lambda x: -x
    )
