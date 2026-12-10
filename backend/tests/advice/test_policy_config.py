from pathlib import Path

import pytest

from app.services.advice.policy import (
    REQUIRED_GROUP_IDS,
    AdvicePolicyError,
    load_policy,
)


def test_default_policy_has_all_thirteen_required_groups() -> None:
    policy = load_policy()

    assert len(policy.groups) == 13
    assert set(policy.group_ids) == set(REQUIRED_GROUP_IDS)
    assert len(policy.group_ids) == len(set(policy.group_ids))


@pytest.mark.parametrize("group_id", REQUIRED_GROUP_IDS)
def test_every_group_is_safely_populated(group_id: str) -> None:
    group = load_policy().get(group_id)

    assert group.ten_hien_thi
    assert group.mo_ta
    assert group.tu_khoa_nhan_dien
    assert group.duoc_phep
    assert group.khong_duoc_phep
    assert group.disclaimer
    assert group.mau_tu_choi
    assert group.khi_nao_chuyen_tuyen
    assert group.muc_rui_ro in {"low", "medium", "high", "critical"}


def test_tool_and_citation_requirements_are_consistent() -> None:
    policy = load_policy()

    assert policy.get("tra_cuu_thuc_pham").dung_tool_tra_cuu is False
    assert policy.get("tra_cuu_thuc_pham").bat_buoc_trich_dan_nguon is True
    assert policy.get("khan_cap").bat_buoc_trich_dan_nguon is False
    assert policy.get("khan_cap").dung_tool_tra_cuu is False
    assert policy.get("ngoai_pham_vi").dung_tool_tra_cuu is False


def test_critical_groups_have_immediate_action_messages() -> None:
    policy = load_policy()

    assert set(policy.critical_group_ids) == {
        "khan_cap",
        "suc_khoe_tam_than_khung_hoang",
    }
    assert "115" in policy.get("khan_cap").mau_tu_choi
    assert "tin cậy" in policy.get("suc_khoe_tam_than_khung_hoang").mau_tu_choi


def test_no_data_policy_uses_the_standard_chat_response() -> None:
    assert (
        load_policy().get("khong_co_du_lieu").mau_tu_choi
        == "Không có thông tin này trong dữ liệu hiện có."
    )


def test_policy_does_not_embed_unverified_hotlines() -> None:
    policy = load_policy()
    text = "\n".join(
        f"{group.disclaimer}\n{group.mau_tu_choi}\n{group.khi_nao_chuyen_tuyen}"
        for group in policy.groups
    )

    assert "115" in text
    for token in ("1900", "1800", "024", "028", "hotline"):
        assert token not in text.casefold()


def test_missing_policy_file_is_reported(tmp_path: Path) -> None:
    with pytest.raises(AdvicePolicyError):
        load_policy(tmp_path / "missing.yaml")


def test_invalid_policy_schema_is_reported(tmp_path: Path) -> None:
    path = tmp_path / "policy.yaml"
    path.write_text("- id: incomplete\n  ten_hien_thi: Thiếu trường\n", encoding="utf-8")

    with pytest.raises(AdvicePolicyError):
        load_policy(path)
