from decimal import Decimal

import pytest

from app.services.bmi.models import BmiClassificationRecord
from app.services.bmi.service import BmiClassificationService
from app.services.nutrition.models import FoodRecord
from app.services.nutrition.service import NutritionLookupService
from app.services.routing.models import QueryRoute
from app.services.routing.service import DeterministicQueryRouter, resolve_contextual_query
from app.services.structured.factory import build_fallback_structured_query_service
from app.services.structured.models import StructuredSourceMetadata
from app.services.structured.query_service import StructuredHealthQueryService


FOOD_NAMES = ("Gạo tẻ", "Chuối tiêu", "Cá hồi", "Cà chua")


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("F001 có bao nhiêu kcal?", QueryRoute.STRUCTURED_NUTRITION),
        ("100 g gạo tẻ cung cấp bao nhiêu năng lượng?", QueryRoute.STRUCTURED_NUTRITION),
        ("Chuối tiêu có bao nhiêu đường?", QueryRoute.STRUCTURED_NUTRITION),
        ("Cá hồi chứa bao nhiêu đạm?", QueryRoute.STRUCTURED_NUTRITION),
        ("BMI 22,5 thuộc nhóm nào?", QueryRoute.STRUCTURED_BMI),
        (
            "Cân nặng 70 kg, chiều cao 1,70 m thì BMI bao nhiêu?",
            QueryRoute.STRUCTURED_BMI,
        ),
        ("Cân nặng 65 kg và chiều cao 170 cm.", QueryRoute.STRUCTURED_BMI),
        ("Phân loại BMI cho người trưởng thành", QueryRoute.STRUCTURED_BMI),
        (
            "Một khẩu phần ăn cân bằng gồm những nhóm thực phẩm nào?",
            QueryRoute.RAG_HEALTH,
        ),
        ("Người tiểu đường nên ăn chất xơ thế nào?", QueryRoute.RAG_HEALTH),
        ("Bảo quản thực phẩm trong tủ lạnh đúng cách", QueryRoute.RAG_HEALTH),
        ("Uống bao nhiêu nước mỗi ngày là đủ?", QueryRoute.RAG_HEALTH),
        ("Mình nên chọn món gì sau buổi tập tối?", QueryRoute.RAG_HEALTH),
        (
            "Nếu muốn uống thứ gì đó thay nước ngọt, bạn gợi ý món nào hợp với mình?",
            QueryRoute.RAG_HEALTH,
        ),
        ("Nên hạn chế muối như thế nào?", QueryRoute.RAG_HEALTH),
        ("Người cao tuổi nên vận động ra sao?", QueryRoute.RAG_HEALTH),
        (
            "Trẻ bú mẹ 6-8 tháng tuổi cần ăn mấy bữa mỗi ngày?",
            QueryRoute.RAG_HEALTH,
        ),
        (
            "Trẻ bú mẹ 12-23 tháng tuổi nên ăn bao nhiêu bữa chính và mấy bữa phụ?",
            QueryRoute.RAG_HEALTH,
        ),
        ("Thời tiết hôm nay thế nào?", QueryRoute.UNKNOWN),
        ("Giá cổ phiếu hôm nay?", QueryRoute.UNKNOWN),
        ("Làm sao để học lập trình Python?", QueryRoute.UNKNOWN),
        ("Luật giao thông đường bộ quy định gì?", QueryRoute.UNKNOWN),
        ("Đặt vé máy bay đi Đà Nẵng ở đâu?", QueryRoute.UNKNOWN),
        ("Giải phương trình bậc hai như thế nào?", QueryRoute.UNKNOWN),
    ],
)
def test_router_selects_explainable_route(query: str, expected: QueryRoute) -> None:
    result = DeterministicQueryRouter(food_names=FOOD_NAMES).route(query)

    assert result.route == expected
    assert result.reason
    assert result.normalized_query
    assert not hasattr(result, "confidence")


def test_blank_query_is_unknown() -> None:
    result = DeterministicQueryRouter().route("   ")

    assert result.route == QueryRoute.UNKNOWN
    assert result.reason == "blank_query"


def test_known_food_name_requires_a_complete_token_match() -> None:
    router = DeterministicQueryRouter(food_names=("Cá",))

    assert router.route("Cá hồi có bao nhiêu kcal?").route == QueryRoute.STRUCTURED_NUTRITION
    assert router.route("Cách học lập trình?").route == QueryRoute.UNKNOWN


def test_weight_or_height_alone_does_not_route_to_bmi() -> None:
    router = DeterministicQueryRouter(food_names=FOOD_NAMES)

    assert router.route("Cân nặng 70 kg có bình thường không?").route == QueryRoute.UNKNOWN
    assert router.route("Chiều cao 1,70 m có cao không?").route == QueryRoute.UNKNOWN


def test_contextual_follow_up_inserts_known_food_from_history() -> None:
    history = [{"role": "user", "content": "Chuối tiêu có bao nhiêu kcal?"}]

    resolved = resolve_contextual_query(
        "Thực phẩm này có bao nhiêu kcal?",
        history,
        known_foods=FOOD_NAMES,
    )

    assert resolved.startswith("Chuối tiêu")


def test_contextual_follow_up_prefers_food_code_in_history() -> None:
    history = [{"role": "user", "content": "F016 là thực phẩm gì?"}]

    resolved = resolve_contextual_query(
        "Thực phẩm này có bao nhiêu kcal?",
        history,
        known_foods=FOOD_NAMES,
    )

    assert resolved.startswith("F016")


def test_contextual_follow_up_without_history_is_unchanged() -> None:
    query = "Thực phẩm này có bao nhiêu kcal?"

    assert resolve_contextual_query(query, (), known_foods=FOOD_NAMES) == query


def _nutrition_source() -> StructuredSourceMetadata:
    return StructuredSourceMetadata(
        document_id="food-composition-table",
        title="Bảng thành phần dinh dưỡng",
        provenance_type="unverified",
        publisher="Tài liệu tham khảo nội bộ",
        audience="Người trưởng thành",
        region="Việt Nam",
    )


def _bmi_source() -> StructuredSourceMetadata:
    return StructuredSourceMetadata(
        document_id="bmi-classification-table",
        title="Phân loại BMI",
        provenance_type="derived_from_official_web",
        publisher="Bộ Y tế Việt Nam",
        audience="Người trưởng thành",
        region="Việt Nam",
    )


def _food_records() -> tuple[FoodRecord, ...]:
    return (
        FoodRecord(
            sequence_number=1,
            food_code="F001",
            food_name="Gạo tẻ",
            food_group="Ngũ cốc",
            energy_kcal=Decimal("344"),
            protein_g=Decimal("7.9"),
            carbohydrate_g=Decimal("75.9"),
            fat_g=Decimal("1.0"),
            fiber_g=Decimal("1.0"),
            sugar_g=Decimal("0.1"),
            sodium_mg=Decimal("2"),
            calcium_mg=Decimal("30"),
            iron_mg=Decimal("1.4"),
            vitamin_c_mg=Decimal("0"),
            source_document_id="food-composition-table",
        ),
        FoodRecord(
            sequence_number=16,
            food_code="F016",
            food_name="Chuối tiêu",
            food_group="Trái cây",
            energy_kcal=Decimal("89"),
            protein_g=Decimal("1.1"),
            carbohydrate_g=Decimal("22.8"),
            fat_g=Decimal("0.3"),
            fiber_g=Decimal("2.6"),
            sugar_g=Decimal("12.2"),
            sodium_mg=Decimal("1"),
            calcium_mg=Decimal("6"),
            iron_mg=Decimal("0.3"),
            vitamin_c_mg=Decimal("8.7"),
            source_document_id="food-composition-table",
        ),
    )


def _bmi_records() -> tuple[BmiClassificationRecord, ...]:
    rows = (
        ("Thiếu cân", "0", "18.5", "Thấp"),
        ("Bình thường", "18.5", "23.0", "Thấp"),
        ("Thừa cân", "23.0", "25.0", "Trung bình"),
        ("Béo phì độ I", "25.0", "30.0", "Cao"),
        ("Béo phì độ II", "30.0", "35.0", "Rất cao"),
        ("Béo phì độ III", "35.0", None, "Rất cao"),
    )
    return tuple(
        BmiClassificationRecord(
            sequence_number=index,
            category=category,
            bmi_min=Decimal(minimum),
            bmi_max=Decimal(maximum) if maximum else None,
            risk_level=risk_level,
            advice="Tham khảo chuyên gia dinh dưỡng.",
            source_document_id="bmi-classification-table",
        )
        for index, (category, minimum, maximum, risk_level) in enumerate(rows, start=1)
    )


def _structured_service() -> StructuredHealthQueryService:
    nutrition = NutritionLookupService(_food_records(), source=_nutrition_source())
    bmi = BmiClassificationService(_bmi_records(), source=_bmi_source())
    return StructuredHealthQueryService(
        router=DeterministicQueryRouter(food_names=nutrition.food_names),
        nutrition=nutrition,
        bmi=bmi,
    )


def test_structured_nutrition_returns_csv_data_and_source() -> None:
    result = _structured_service().query("F001 có bao nhiêu kcal?")

    assert result.route == QueryRoute.STRUCTURED_NUTRITION
    assert result.data is not None
    assert result.data["food_code"] == "F001"
    assert result.data["energy_kcal"] == "344"
    assert result.sources[0].document_id == "food-composition-table"


def test_structured_bmi_computes_from_weight_and_height() -> None:
    result = _structured_service().query("Cân nặng 70 kg, chiều cao 1,70 m")

    assert result.route == QueryRoute.STRUCTURED_BMI
    assert result.data is not None
    assert result.data["bmi"] == "24.2"
    assert result.data["category"] == "Thừa cân"
    assert result.sources[0].document_id == "bmi-classification-table"


def test_structured_bmi_classifies_direct_values() -> None:
    service = _structured_service()

    normal = service.query("BMI 22,9")
    overweight = service.query("BMI 23")

    assert normal.data["bmi"] == "22.9"
    assert normal.data["category"] == "Bình thường"
    assert overweight.data["bmi"] == "23.0"
    assert overweight.data["category"] == "Thừa cân"


def test_structured_bmi_returns_all_ranges_for_classification_query() -> None:
    result = _structured_service().query("Phân loại BMI")

    assert result.route == QueryRoute.STRUCTURED_BMI
    assert result.data is not None
    assert len(result.data["bmi_ranges"]) == 6
    assert result.data["bmi_ranges"][-1]["bmi_max"] is None


def test_structured_nutrition_uses_history_for_contextual_question() -> None:
    history = [{"role": "user", "content": "Chuối tiêu có bao nhiêu kcal?"}]

    result = _structured_service().query(
        "Thực phẩm này có bao nhiêu kcal?", history=history
    )

    assert result.route == QueryRoute.STRUCTURED_NUTRITION
    assert result.data is not None
    assert result.data["food_code"] == "F016"


def test_unknown_food_does_not_fabricate_data() -> None:
    result = _structured_service().query("F999 có bao nhiêu kcal?")

    assert result.route == QueryRoute.STRUCTURED_NUTRITION
    assert result.data is None
    assert result.sources == ()


def test_fallback_structured_service_never_raises() -> None:
    result = build_fallback_structured_query_service().query("F001")

    assert result.route == QueryRoute.STRUCTURED_NUTRITION
    assert result.data is None
