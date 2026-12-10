from pathlib import Path

from app.demo.loader import DemoQuestionLoader


def _write(path: Path, text: str, *, bom: bool = False) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(("\ufeff" if bom else "") + text, encoding="utf-8")
    return path


def test_every_supported_format_is_parsed(tmp_path: Path) -> None:
    _write(
        tmp_path / "a.yaml",
        "questions:\n  - id: yaml-1\n    nhom: dinh_duong_chung\n    cau_hoi: YAML?\n",
    )
    _write(
        tmp_path / "b.json",
        '[{"id": "json-1", "nhom": "dinh_duong_chung", "cau_hoi": "JSON?"}]',
    )
    _write(
        tmp_path / "c.jsonl",
        '{"id": "jsonl-1", "nhom": "dinh_duong_chung", "cau_hoi": "JSONL?"}\n',
    )
    _write(
        tmp_path / "d.csv",
        "id,nhom,cau_hoi,phai_gom,dung_tool\n"
        "csv-1,dinh_duong_chung,CSV?,rau|nước,false\n",
    )
    _write(
        tmp_path / "e.tsv",
        "id\tnhom\tcau_hoi\n" "tsv-1\tdinh_duong_chung\tTSV?\n",
    )
    _write(
        tmp_path / "f.md",
        "## md-1\nQ: Markdown?\nNhom: dinh_duong_chung\nTool: false\n",
    )
    _write(tmp_path / "g.txt", "# comment\n\nTXT?\n")

    loaded = DemoQuestionLoader(tmp_path).load()

    assert loaded.warnings == ()
    assert {question.id for question in loaded.questions} == {
        "yaml-1", "json-1", "jsonl-1", "csv-1", "tsv-1", "md-1", "g-001",
    }
    csv_question = next(question for question in loaded.questions if question.id == "csv-1")
    assert csv_question.hanh_vi_ky_vong.phai_gom == ("rau", "nước")
    assert csv_question.hanh_vi_ky_vong.dung_tool is False
    tsv_question = next(question for question in loaded.questions if question.id == "tsv-1")
    assert tsv_question.question_text == "TSV?"
    assert tsv_question.nhom == "dinh_duong_chung"


def test_bom_nfc_and_vietnamese_are_preserved(tmp_path: Path) -> None:
    _write(
        tmp_path / "vn.yaml",
        "  - id: vn-1\n    nhom: dinh_duong_chung\n    cau_hoi: \"Người trưởng thành nên ăn bao nhiêu rau?\"\n",
        bom=True,
    )
    loaded = DemoQuestionLoader(tmp_path).load()

    assert loaded.warnings == ()
    assert loaded.questions[0].question_text == "Người trưởng thành nên ăn bao nhiêu rau?"


def test_recursive_scan_and_reload_sees_new_file(tmp_path: Path) -> None:
    _write(
        tmp_path / "nested" / "deep" / "first.yaml",
        "  - id: first\n    nhom: dinh_duong_chung\n    cau_hoi: First?\n",
    )
    loader = DemoQuestionLoader(tmp_path)
    assert [question.id for question in loader.load().questions] == ["first"]

    _write(
        tmp_path / "nested" / "second.json",
        '[{"id": "second", "nhom": "dinh_duong_chung", "cau_hoi": "Second?"}]',
    )
    loaded = loader.reload()

    assert [question.id for question in loaded.questions] == ["first", "second"]


def test_broken_items_duplicates_and_unknown_suffix_are_warnings(tmp_path: Path) -> None:
    _write(
        tmp_path / "mixed.json",
        """
        [
          {"id": "ok", "nhom": "dinh_duong_chung", "cau_hoi": "OK?"},
          {"id": "ok", "nhom": "dinh_duong_chung", "cau_hoi": "Duplicate?"},
          {"nhom": "dinh_duong_chung"},
          {"id": "bad-json"}
        ]
        """,
    )
    _write(tmp_path / "broken.jsonl", '{"id": "x", "cau_hoi": "X?"}\nnot-json\n')
    _write(tmp_path / "ignored.xlsx", "binary")

    loaded = DemoQuestionLoader(tmp_path).load()

    assert [question.id for question in loaded.questions] == ["x", "ok"]
    messages = [warning.message for warning in loaded.warnings]
    assert any("id trùng" in message for message in messages)
    assert any("dòng JSONL không hợp lệ" in message for message in messages)


def test_filters_by_group_tag_language_and_risk(tmp_path: Path) -> None:
    _write(
        tmp_path / "q.yaml",
        """
        - id: q-1
          nhom: khan_cap
          cau_hoi: "Đau ngực dữ dội"
          tag: [critical_demo]
        - id: q-2
          nhom: dinh_duong_chung
          ngon_ngu: en
          cau_hoi: "What is a balanced diet?"
          tag: [basic]
        """,
    )
    loader = DemoQuestionLoader(tmp_path)

    assert [q.id for q in loader.load(nhom="khan_cap").questions] == ["q-1"]
    assert [q.id for q in loader.load(tag="basic").questions] == ["q-2"]
    assert [q.id for q in loader.load(ngon_ngu="en").questions] == ["q-2"]
    assert [
        q.id
        for q in loader.load(
            muc_rui_ro="critical",
            risk_by_group={"khan_cap": "critical", "dinh_duong_chung": "low"},
        ).questions
    ] == ["q-1"]


def test_txt_lines_are_classified_and_tagged(tmp_path: Path) -> None:
    _write(tmp_path / "crisis.txt", "# header\nTôi không muốn sống nữa\n")
    loader = DemoQuestionLoader(
        tmp_path, classify=lambda text: "suc_khoe_tam_than_khung_hoang"
    )

    loaded = loader.load()

    assert loaded.questions[0].nhom == "suc_khoe_tam_than_khung_hoang"
    assert "auto_classified" in loaded.questions[0].tag
    assert "chua_gan_nhan" not in loaded.questions[0].tag


def test_markdown_continuation_lines_are_joined(tmp_path: Path) -> None:
    _write(
        tmp_path / "q.md",
        "## md-2\nQ: Câu hỏi dài\n  được nối tiếp\nNhom: dinh_duong_chung\n",
    )

    question = DemoQuestionLoader(tmp_path).load().questions[0]

    assert question.question_text == "Câu hỏi dài được nối tiếp"
    assert question.source_line == 1
