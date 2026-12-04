from lib.types import BatchAction, RuleResult, RuleSpec

# Thứ tự nghiêm trọng tăng dần, dùng cho cả action của một rule và action của cả lô.
SEVERITY_ORDER: tuple[BatchAction, ...] = ("PASS", "WARN", "QUARANTINE", "HOLD")


def summarize_rule(rule: RuleSpec, eligible_count: int, bad_ids: list[str]) -> RuleResult:
    """Nhận đặc tả rule, số đơn vị đủ điều kiện và danh sách ID lỗi có thể lặp.
    Trả RuleResult có ID chuẩn hóa, tỷ lệ đạt, outcome, severity và action.
    Mẫu số 0 cho NO_DATA và tỷ lệ None. Báo lỗi nếu số ID lỗi phân biệt vượt mẫu số.
    Q01 có 2/3 đơn vị lỗi, tỷ lệ đạt là 1/3. Q06 có 1/20 đơn vị lỗi vẫn đạt 0,95.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch2 s9–s19 và Ch3 s20–s31.
    """
    # Một đơn vị vi phạm nhiều lần vẫn chỉ tính một lần.
    failures = sorted(set(bad_ids))
    if len(failures) > eligible_count:
        raise ValueError(
            f"{rule.rule_id}: {len(failures)} ID lỗi phân biệt vượt mẫu số {eligible_count}"
        )

    if eligible_count == 0:
        # Mẫu số rỗng không phải PASS: chưa đo được thì chưa kết luận được.
        pass_rate: float | None = None
        outcome = "NO_DATA"
    else:
        passed = eligible_count - len(failures)
        pass_rate = passed / eligible_count
        # So tại đúng biên bằng phép nhân chéo để tránh sai số số thực.
        outcome = "PASS" if passed * 100 >= rule.threshold * eligible_count else "FAIL"

    if outcome == "NO_DATA":
        action: BatchAction = "WARN" if rule.severity == "WARN" else "HOLD"
    elif outcome == "PASS":
        action = "PASS"
    else:
        action = rule.action

    return RuleResult(
        rule_id=rule.rule_id,
        eligible_count=eligible_count,
        bad_ids=failures,
        pass_rate=pass_rate,
        outcome=outcome,
        severity=rule.severity,
        action=action,
    )


def decide_action(results: list[RuleResult]) -> BatchAction:
    """Nhận danh sách RuleResult của cùng lô.
    Trả BatchAction nghiêm trọng nhất theo thứ tự của rule.
    Danh sách rỗng trả PASS.
    Một kết quả WARN và một kết quả QUARANTINE cho action QUARANTINE.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch2 s9–s19 và Ch3 s20–s31.
    """
    return max(
        (result.action for result in results),
        key=SEVERITY_ORDER.index,
        default="PASS",
    )
