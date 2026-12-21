import pytest

from api.main import time_to_minutes


# 時刻を分に変換できるか確認する
def test_time_to_minutes():
    result = time_to_minutes("09:30")

    assert result == 570


# 時刻の形式が間違っている場合はエラーになるか確認する
def test_time_to_minutes_invalid_format():
    with pytest.raises(ValueError):
        time_to_minutes("abc")


# 存在しない時刻の場合はエラーになるか確認する
def test_time_to_minutes_invalid_time():
    with pytest.raises(ValueError):
        time_to_minutes("25:00")


# Python側では24:00を通常の時刻として扱わないことを確認する
def test_time_to_minutes_24_hour():
    with pytest.raises(ValueError):
        time_to_minutes("24:00")
