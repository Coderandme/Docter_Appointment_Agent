from agent.pronunciation import speakable


def test_name_respelled():
    assert speakable("Dr. Mehta is free.") == "Dr. Mayta is free."
    assert speakable("Mehtab stays") == "Mehtab stays"


def test_times_on_the_hour_drop_the_zeros():
    assert speakable("at 2:00 PM or 10:00 AM") == "at 2 PM or 10 AM"
    assert speakable("at 3:00 p.m.") == "at 3 PM"


def test_other_times_unchanged():
    assert speakable("at 9:30 AM") == "at 9:30 AM"


def test_phone_number_digits_spelled_with_zero():
    assert speakable("your number is 9 8 0 1 0, 5 3 0 8 9.") == (
        "your number is nine eight zero one zero, five three zero eight nine."
    )
    assert speakable("call 98010 53089") == (
        "call nine eight zero one zero five three zero eight nine"
    )


def test_dates_and_small_numbers_unchanged():
    text = "Thursday the 3rd, 10-digit number, 2 slots, room 101"
    assert speakable(text) == text
