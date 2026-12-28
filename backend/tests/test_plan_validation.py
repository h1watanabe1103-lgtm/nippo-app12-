from api.main import BusinessPlanInput, validate_business_plan


def make_task(number):
    return {
        "id": f"task-{number}",
        "category": "開発",
        "taskName": f"作業{number}",
        "estimatedMinutes": 15,
        "deadline": "",
        "remarks": "",
    }


def make_plan(slots):
    plan_data = {
        "targetDate": "2026-12-16",
        "userId": 1,
        "proposalCount": 0,
        "resultCheckCount": 0,
        "priorityResponse": "",
        "slots": slots,
    }

    return BusinessPlanInput.model_validate(plan_data)


# 3つの時間帯に、それぞれ6行まで入力できるか確認する
def test_each_time_band_accepts_six_rows():
    slots = {
        "1": [make_task(number) for number in range(1, 7)],
        "2": [make_task(number) for number in range(1, 7)],
        "3": [make_task(number) for number in range(1, 7)],
    }

    plan = make_plan(slots)
    errors = validate_business_plan(plan)

    assert errors == []


# どの時間帯でも7行目を入力するとエラーになるか確認する
def test_each_time_band_rejects_seven_rows():
    band_labels = {
        "1": "午前",
        "2": "午後（前半）",
        "3": "午後（後半）",
    }

    for band_id, band_label in band_labels.items():
        slots = {
            "1": [],
            "2": [],
            "3": [],
        }
        slots[band_id] = [
            make_task(number) for number in range(1, 8)
        ]

        plan = make_plan(slots)
        errors = validate_business_plan(plan)

        assert f"{band_label}は6行まで入力できます。" in errors

# 標準候補にない作業分類も追加して保存できるか確認する
def test_accepts_custom_category():
    slots = {
        "1": [{**make_task(1), "category": "社内勉強会"}],
        "2": [],
        "3": [],
    }

    plan = make_plan(slots)
    errors = validate_business_plan(plan)

    assert errors == []


# 作業分類が空欄の場合はエラーになるか確認する
def test_rejects_empty_category():
    slots = {
        "1": [{**make_task(1), "category": " "}],
        "2": [],
        "3": [],
    }

    plan = make_plan(slots)
    errors = validate_business_plan(plan)

    assert "午前 1行目：作業分類は1～30文字で入力してください。" in errors
