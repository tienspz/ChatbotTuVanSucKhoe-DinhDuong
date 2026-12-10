from app.services.retrieval.query_expansion import (
    expand_retrieval_queries,
    retrieval_query_terms,
)


def test_balanced_meal_query_expands_to_english_corpus_concepts() -> None:
    query = "Một khẩu phần ăn cân bằng gồm những nhóm thực phẩm nào?"

    expanded = expand_retrieval_queries(query)

    assert expanded[0] == query
    assert any("balanced diet food groups" in item for item in expanded[1:])
    assert {"khau", "can", "bang", "vegetables", "protein"} <= retrieval_query_terms(query)


def test_unmatched_query_is_not_modified() -> None:
    query = "Thủ đô của Pháp là gì?"

    assert expand_retrieval_queries(query) == (query,)
