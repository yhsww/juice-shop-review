from automation.executor import text_mismatch


def test_text_mismatch_reports_missing_and_unexpected_text():
    page = "Your Basket\n  Apple Juice (1000ml)\t2"
    assert text_mismatch(page, ["Apple Juice (1000ml) 2"], []) == ""
    assert "ausente" in text_mismatch(page, ["Apple Juice (1000ml) 3"], [])
    assert "presente" in text_mismatch(page, [], ["apple juice"])
