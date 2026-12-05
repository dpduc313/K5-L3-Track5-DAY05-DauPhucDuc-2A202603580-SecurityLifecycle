from typing import Literal

from lib.contracts import (contract_columns, contract_primary_key, enum, fixture_valid, logical_type,
                           migration_matches, valid_contract, version)
from lib.types import Approval, Change, CiResult, Contract, Migration, Ownership

# Chỉ mở rộng kiểu số nguyên là tương thích. Mọi đổi kiểu khác đều phá tương thích.
_WIDENING_TYPES = {("int", "bigint")}

# Mức bump tối thiểu của từng dạng thay đổi tương thích.
_COMPATIBLE_BUMP = {"DESCRIPTION": "patch"}

_BUMP_RANK = {"patch": 0, "minor": 1, "major": 2}


def classify_changes(base: Contract, proposed: Contract) -> list[Change]:
    """Nhận hợp đồng ODCS base và candidate đã đọc.
    Trả danh sách Change có trường, dạng thay đổi và mức tương thích.
    Đổi tên được biểu diễn bằng hai thay đổi. Xét cả enum, khóa chính và mô tả.
    Đổi status thành order_status từ 1.4.0 lên 1.5.0 tạo 2 thay đổi phá tương thích.
    kind thuộc REMOVE, ADD, TYPE, REQUIRED, ENUM, DESCRIPTION, CLASSIFICATION, PRIMARY_KEY.
    classification là BREAKING hoặc COMPATIBLE theo docs/CONTRACT_RULES.md.
    Phần cột mất và cột thêm đã cấp sẵn. Cần bổ sung cột chung và khóa chính.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch4 s32–s44, Ch6 s59–s66 và s95.
    """
    old, new = contract_columns(base), contract_columns(proposed)
    changes = []
    for field in sorted(old.keys() - new.keys()):
        changes.append(Change(field, "REMOVE", "BREAKING", old[field]))
    for field in sorted(new.keys() - old.keys()):
        classification = "BREAKING" if new[field].get("required") else "COMPATIBLE"
        changes.append(Change(field, "ADD", classification, after=new[field]))
    # Cột chung: dùng logical_type, enum, required, description, classification.
    for field in sorted(old.keys() & new.keys()):
        before, after = old[field], new[field]

        old_type, new_type = logical_type(before), logical_type(after)
        if old_type != new_type:
            widening = (old_type, new_type) in _WIDENING_TYPES
            changes.append(Change(field, "TYPE", "COMPATIBLE" if widening else "BREAKING",
                                  before, after))

        was_required, is_required = bool(before.get("required")), bool(after.get("required"))
        if was_required != is_required:
            # Nới điều kiện là tương thích; thắt lại thì consumer cũ gửi thiếu cột.
            changes.append(Change(field, "REQUIRED", "COMPATIBLE" if was_required else "BREAKING",
                                  before, after))

        old_enum, new_enum = enum(before), enum(after)
        if old_enum != new_enum:
            # Miền rộng ra là tương thích. Thu hẹp, hoặc thêm miền vào cột chưa có miền,
            # đều loại bỏ giá trị mà consumer đang gửi.
            widening = new_enum is None or (old_enum is not None and set(old_enum) <= set(new_enum))
            changes.append(Change(field, "ENUM", "COMPATIBLE" if widening else "BREAKING",
                                  before, after))

        if before.get("description") != after.get("description"):
            changes.append(Change(field, "DESCRIPTION", "COMPATIBLE", before, after))

        if before.get("classification") != after.get("classification"):
            changes.append(Change(field, "CLASSIFICATION", "COMPATIBLE", before, after))

    # Khóa chính: so contract_primary_key(base) với contract_primary_key(proposed).
    old_key, new_key = contract_primary_key(base), contract_primary_key(proposed)
    if old_key != new_key:
        changes.append(Change("", "PRIMARY_KEY", "BREAKING", old_key, new_key))

    return changes


def required_bump(changes: list[Change]) -> Literal["major", "minor", "patch"]:
    """Nhận danh sách Change từ phép so hợp đồng.
    Trả major, minor hoặc patch tối thiểu theo thay đổi nghiêm trọng nhất.
    Danh sách rỗng có mức tối thiểu patch.
    Thêm 1 cột optional và sửa 1 mô tả yêu cầu minor, ví dụ 1.4.0 lên 1.5.0.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch4 s32–s44, Ch6 s59–s66 và s95.
    """
    levels = ["patch"]
    for change in changes:
        if change.classification == "BREAKING":
            levels.append("major")
        else:
            levels.append(_COMPATIBLE_BUMP.get(change.kind, "minor"))
    return max(levels, key=_BUMP_RANK.__getitem__)


def _reached(base_version: tuple, proposed_version: tuple, level: str) -> bool:
    """True khi candidate đã tăng phiên bản tới đúng mức level so với base."""
    if level == "major":
        return proposed_version[0] > base_version[0]
    if level == "minor":
        return proposed_version[:2] > base_version[:2]
    return proposed_version > base_version


def contract_gate(base: Contract, proposed: Contract, migration: Migration | None,
                  trusted_approvals: list[Approval], ownership: Ownership,
                  rows: list[dict[str, object]]) -> CiResult:
    """Nhận base, candidate, migration tùy chọn, registry phê duyệt tin cậy, ownership và các hàng fixture.
    Trả CiResult(decision, reason, fixture_check, changes). decision là PASS hoặc BLOCK.
    reason theo bảng "Thứ tự quyết định" trong docs/CONTRACT_RULES.md. Hai reason khi PASS là
    COMPATIBLE_CHANGE (không tăng major) và MIGRATION_VERIFIED (tăng major).
    fixture_check là SKIPPED khi chưa chạy fixture, PASS hoặc FAIL khi đã chạy.
    version(contract) trả bộ số (major, minor, patch). migration_matches và fixture_valid
    được cấp sẵn trong lib/contracts.py.
    Kiểm hình dạng và phiên bản trước khi kiểm phê duyệt, migration và fixture. Fixture rỗng không xác nhận migration.
    Đổi cột ở 1.5.0 bị BLOCK. Candidate 2.0.0 cần đủ phê duyệt khớp digest và fixture đạt.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch4 s32–s44, Ch6 s59–s66 và s95.
    """
    if (not valid_contract(base) or not valid_contract(proposed)
            or base.document["id"] != proposed.document["id"]):
        return CiResult("BLOCK", "INVALID_CONTRACT")
    changes = classify_changes(base, proposed)

    minimum = required_bump(changes)
    base_version, proposed_version = version(base), version(proposed)
    major_bump = _reached(base_version, proposed_version, "major")

    if minimum == "major" and not major_bump:
        return CiResult("BLOCK", "BREAKING_REQUIRES_MAJOR", "SKIPPED", changes)
    if not _reached(base_version, proposed_version, minimum):
        return CiResult("BLOCK", "VERSION_BUMP_TOO_SMALL", "SKIPPED", changes)

    if major_bump:
        # Phê duyệt phải gắn đúng phiên bản đích và đúng digest của chính tệp candidate,
        # để một phê duyệt cũ không hợp thức hóa bản sửa sau đó.
        approved = {approval.consumer_id for approval in trusted_approvals
                    if approval.to_version == proposed.document["version"]
                    and approval.candidate_sha256 == proposed.sha256}
        if not ownership.required_consumers <= approved:
            return CiResult("BLOCK", "MISSING_CONSUMER_APPROVAL", "SKIPPED", changes)
        if not migration_matches(base, proposed, migration):
            return CiResult("BLOCK", "MIGRATION_MISMATCH", "SKIPPED", changes)

    # Fixture chạy cuối, sau khi các điều kiện trước đã qua, để xác nhận consumer
    # đọc được dữ liệu theo schema mới. Migration chỉ truyền khi tăng major.
    if not fixture_valid(proposed, rows, migration if major_bump else None):
        return CiResult("BLOCK", "FIXTURE_FAILED", "FAIL", changes)

    reason = "MIGRATION_VERIFIED" if major_bump else "COMPATIBLE_CHANGE"
    return CiResult("PASS", reason, "PASS", changes)
