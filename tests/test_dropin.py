"""ftst must behave exactly like tqdm, including every pattern used in kraken."""
import io
import multiprocessing as mp
import threading
import time
from functools import partial

import pytest
import tqdm as real_tqdm_module
from tqdm import tqdm as real_tqdm

import ftst
from ftst import tqdm, trange


def render(cls, **kwargs):
    out = io.StringIO()
    with cls(total=10, file=out, mininterval=0, miniters=1, ascii=True, ncols=80, desc="job", **kwargs) as bar:
        for i in range(10):
            bar.update()
            bar.set_postfix(step=i)
    # strip the timing parts which legitimately differ
    # bar width depends on the timing text, so compare the label and counters
    lines = [line for line in out.getvalue().split("\r") if line.strip()]
    return [(line.split("|")[0], line.split("|")[2].split("[")[0].strip()) for line in lines]


def test_is_a_tqdm_subclass():
    assert issubclass(tqdm, real_tqdm)
    assert isinstance(tqdm(disable=True), real_tqdm)


def test_terminal_output_matches_tqdm():
    assert render(tqdm) == render(real_tqdm)


def test_iteration_and_trange():
    out = io.StringIO()
    assert list(tqdm([1, 2, 3], file=out)) == [1, 2, 3]
    assert list(trange(4, file=out)) == [0, 1, 2, 3]
    assert list(trange(1, 7, 2, file=out)) == [1, 3, 5]
    assert "3/3" in out.getvalue()


def test_common_kwargs_and_methods():
    out = io.StringIO()
    bar = tqdm(total=100, desc="d", unit="B", unit_scale=True, unit_divisor=1024, leave=False,
               position=0, dynamic_ncols=False, smoothing=0.1, initial=5, colour="green",
               bar_format="{l_bar}{bar}| {n_fmt}/{total_fmt}", file=out, mininterval=0)
    bar.update(10)
    bar.set_description("new desc")
    bar.set_description_str("raw desc")
    bar.set_postfix(loss=0.5, acc="0.9")
    bar.set_postfix_str("custom")
    bar.refresh()
    bar.clear()
    bar.reset(total=50)
    bar.update(25)
    assert bar.n == 25 and bar.total == 50
    assert bar.format_dict["prefix"] == "raw desc"
    with bar.external_write_mode(file=out):
        out.write("hello\n")
    bar.unpause()
    bar.close()
    bar.close()  # closing twice is fine, as in tqdm


def test_write_classmethod_with_open_bar(capsys):
    with tqdm(total=2) as bar:
        tqdm.write("polling the proxy failed: oops")
        bar.update(2)
    captured = capsys.readouterr()
    assert "polling the proxy failed: oops" in captured.out


def test_nested_positions():
    out = io.StringIO()
    for _ in tqdm(range(2), position=0, file=out, desc="outer"):
        for _ in tqdm(range(3), position=1, leave=False, file=out, desc="inner"):
            pass
    assert "outer" in out.getvalue() and "inner" in out.getvalue()


def test_disable_and_generators():
    assert list(tqdm((i for i in range(3)), disable=True)) == [0, 1, 2]
    with tqdm(total=None, file=io.StringIO()) as bar:  # unknown total
        bar.update(7)
    assert bar.n == 7


def test_update_from_threads():
    with tqdm(total=400, file=io.StringIO()) as bar:
        threads = [threading.Thread(target=lambda: [bar.update() for _ in range(100)]) for _ in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
    assert bar.n == 400


def _work(batch):
    return [x * 2 for x in batch]


def _save(results, bar):
    bar.update(len(results))


def test_kraken_pool_pattern():
    """wrap.py: tqdm(total=...) as a context manager, updated from Pool callbacks."""
    todo = list(range(40))
    batches = [todo[i:i + 4] for i in range(0, len(todo), 4)]
    with mp.Pool(2) as pool, tqdm(total=len(todo), file=io.StringIO()) as bar:
        for batch in batches:
            pool.apply_async(_work, (batch,), callback=partial(_save, bar=bar),
                             error_callback=lambda e: tqdm.write("batch failed: {!r}".format(e)))
        pool.close()
        pool.join()
    assert bar.n == 40


def test_submodules_mirror_tqdm():
    import ftst.asyncio
    import ftst.auto
    import ftst.autonotebook
    import ftst.contrib
    import ftst.contrib.concurrent
    import ftst.contrib.logging
    import ftst.notebook
    import ftst.std

    assert issubclass(ftst.auto.tqdm, real_tqdm_module.auto.tqdm)
    assert issubclass(ftst.std.tqdm, real_tqdm_module.std.tqdm)
    assert list(ftst.auto.trange(3, file=io.StringIO())) == [0, 1, 2]
    assert list(ftst.contrib.tenumerate("ab", file=io.StringIO())) == [(0, "a"), (1, "b")]
    assert ftst.contrib.concurrent.thread_map(abs, [-1, -2], file=io.StringIO()) == [1, 2]
    for name in ("TqdmWarning", "TqdmTypeError", "TqdmKeyError", "TqdmExperimentalWarning"):
        assert getattr(ftst, name) is getattr(real_tqdm_module, name)


def test_asyncio_variant():
    import asyncio

    import ftst.asyncio

    async def main():
        seen = []
        async for i in ftst.asyncio.tqdm(range(3), file=io.StringIO()):
            seen.append(i)
        res = await ftst.asyncio.tqdm.gather(*(asyncio.sleep(0, result=i) for i in range(3)), file=io.StringIO())
        return seen, res

    assert asyncio.run(main()) == ([0, 1, 2], [0, 1, 2])


def test_pandas_integration():
    pd = pytest.importorskip("pandas")
    tqdm.pandas(file=io.StringIO())
    assert pd.Series([1, 2]).progress_apply(lambda x: x + 1).tolist() == [2, 3]


def test_no_reporting_without_host():
    with tqdm(total=1, file=io.StringIO()) as bar:
        bar.update()
    assert getattr(bar, "_ftst_reporter", None) is None
