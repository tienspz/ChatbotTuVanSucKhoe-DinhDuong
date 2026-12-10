import json

import scripts.eval.evaluate_answers as answer_evaluation


def test_recording_retrieval_service_preserves_policy_search_filters():
    expected = (object(),)

    class Delegate:
        def __init__(self):
            self.call = None

        def search(self, query, *, top_k=None, where=None):
            self.call = (query, top_k, where)
            return expected

    delegate = Delegate()
    recorder = answer_evaluation.RecordingRetrievalService(delegate)
    filters = {"topic": "nutrition"}

    assert recorder.search("balanced diet", top_k=8, where=filters) == expected
    assert delegate.call == ("balanced diet", 8, filters)


def test_recorded_vector_counts_accept_baseline_and_current_corpus_sizes(
    tmp_path, monkeypatch
):
    baseline = tmp_path / "baseline.json"
    current = tmp_path / "current.json"
    baseline.write_text(
        json.dumps(
            {"configuration": {"collection_name": "vlu_health_nutrition", "indexed_chunk_count": 51}}
        ),
        encoding="utf-8",
    )
    current.write_text(
        json.dumps(
            {"configuration": {"collection_name": "vlu_health_nutrition", "indexed_chunk_count": 1208}}
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        answer_evaluation,
        "RETRIEVAL_REFERENCE_PATHS",
        (baseline, current),
    )

    assert answer_evaluation._recorded_vector_counts() == {51, 1208}
