from pathlib import Path

from corpus_repository import CountryCorpusRepository


def test_incremental_repository_reconstructs_complete_country_corpus(tmp_path: Path):
    repository = CountryCorpusRepository(
        root=tmp_path / "corpora",
        output_directory=tmp_path / "outputs",
    )
    first = tmp_path / "first.pdf"
    second = tmp_path / "second.pdf"
    first.write_bytes(b"first")
    second.write_bytes(b"second")
    initial = repository.register(country="Brazil", new_paths=[first])
    assert initial.generation == 1
    assert [path.name for path in initial.corpus_paths] == ["first.pdf"]
    update = repository.register(country="Brazil", new_paths=[second])
    assert update.generation == 1
    assert [path.name for path in update.corpus_paths] == ["first.pdf", "second.pdf"]
    assert len(update.newly_registered_paths) == 1
    fresh = repository.register(country="Brazil", new_paths=[second], fresh_corpus=True)
    assert fresh.generation == 2
    assert [path.name for path in fresh.corpus_paths] == ["second.pdf"]
