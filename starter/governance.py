import re

from lib.types import (AccessRequest, Classification, Decision, GatewayConnection,
                       PiiSpan, PiiType, Principal)
from lib.vn_codes import PROVINCE_CODES

# Mẫu email cấp sẵn. Mẫu điện thoại và CCCD viết theo bảng trong docs/POLICY.md.
_EMAIL = r"[A-Za-z0-9!#$%&'*+/=?^_\x60{|}~-]+(?:\.[A-Za-z0-9!#$%&'*+/=?^_\x60{|}~-]+)*@[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?)*\.[A-Za-z]{2,63}"

# Số di động: tiền tố 0 hoặc +84, rồi đúng 9 chữ số, chữ số đầu trong 3, 5, 7, 8, 9.
# Mỗi vị trí giữa các chữ số cho phép tối đa một dấu cách, dấu chấm hoặc gạch nối.
_PHONE = r"(?:0|\+84)[ .\-]?[35789](?:[ .\-]?[0-9]){8}"

# CCCD: đúng 12 chữ số liền nhau, 3 chữ số đầu là mã tỉnh được chấp nhận.
# Đưa danh sách mã tỉnh vào mẫu để một dãy 12 số sai mã tỉnh không chặn mẫu khác.
_NATIONAL_ID = r"(?:" + "|".join(sorted(PROVINCE_CODES)) + r")[0-9]{9}"

# Biên của span. Ký tự ngay trước không được là chữ, số, gạch dưới hay dấu chấm;
# email thêm @, điện thoại thêm + và -, CCCD thêm -. Ký tự ngay sau không được là
# chữ, số hay gạch dưới; email thêm @ và -. Điện thoại và CCCD còn không được nối
# tiếp bằng dấu phân cách rồi chữ số, để không cắt giữa một dãy số dài hơn.
_SPANS = re.compile(
    rf"(?P<EMAIL>(?<![\w.@]){_EMAIL}(?![\w@\-]))"
    rf"|(?P<NATIONAL_ID>(?<![\w.\-]){_NATIONAL_ID}(?!\w)(?![ .\-][0-9]))"
    rf"|(?P<PHONE>(?<![\w.+\-]){_PHONE}(?!\w)(?![ .\-][0-9]))"
)

# Nhận dạng toàn giá trị, không có luật biên vì cả chuỗi phải khớp.
_WHOLE_VALUE: tuple[tuple[PiiType, re.Pattern], ...] = (
    ("EMAIL", re.compile(_EMAIL)),
    ("NATIONAL_ID", re.compile(_NATIONAL_ID)),
    ("PHONE", re.compile(_PHONE)),
)

# Quyền đọc view agent. Vùng không lấy từ request, chỉ lấy từ registry.
_ALLOWED_ROLE = "agent"
_ALLOWED_ACTION = "read"
_ALLOWED_RESOURCE = "orders_agent"

# Câu lệnh cố định của PEP. Tham số duy nhất là vùng lấy từ Decision.
_QUERY = ("SELECT order_id, region, order_status, amount_vnd, masked_email, delivery_note "
          "FROM serving.orders_agent WHERE region = ? ORDER BY order_id")



def detect_pii(value: str | None) -> PiiType | None:
    """Nhận một giá trị chuỗi hoặc None.
    Trả EMAIL, PHONE, NATIONAL_ID khi toàn giá trị khớp, ngược lại trả None.
    Giá trị trống và mã đơn lẫn trong chuỗi được loại. Xét mã tỉnh cho CCCD.
    Số di động có 9 chữ số sau +84 có thể khớp PHONE, còn hotline 1900 6868 thì không.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch7 s67–s82 và s97.
    """
    if not isinstance(value, str):
        return None
    candidate = value.strip()
    if not candidate:
        return None
    for pii_type, pattern in _WHOLE_VALUE:
        if pattern.fullmatch(candidate):
            return pii_type
    return None


def find_pii_spans(text: str) -> list[PiiSpan]:
    """Nhận văn bản tự do, ví dụ ghi chú giao hàng.
    Trả danh sách PiiSpan theo thứ tự vị trí, offset đầu bao gồm và cuối loại trừ.
    Văn bản rỗng cho danh sách rỗng. Bỏ match nằm giữa mã nghiệp vụ và tránh span chồng lấp.
    Chuỗi `Mã 240000` có 0 span. Chuỗi chứa một email độc lập có 1 span.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch7 s67–s82 và s97.
    """
    if not isinstance(text, str) or not text:
        return []
    # finditer quét một lượt từ trái sang phải nên các span không chồng lấp.
    return [PiiSpan(match.start(), match.end(), match.lastgroup)
            for match in _SPANS.finditer(text)]


def classify_columns(samples: dict[str, list[str | None]],
                     threshold: float = 0.8) -> dict[str, Classification]:
    """Nhận ánh xạ tên cột sang danh sách mẫu và ngưỡng từ 0 đến 1.
    Trả ánh xạ tên cột sang nhãn Classification.
    Bỏ mẫu trống. Cột là restricted khi tỉ lệ giá trị detect_pii nhận ra đạt ngưỡng,
    ngược lại là internal. Khi không có mẫu sử dụng được, mặc định restricted.
    4/5 giá trị khớp ở ngưỡng 0,8 cho nhãn restricted.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch7 s67–s82 và s97.
    """
    labels: dict[str, Classification] = {}
    for column, values in samples.items():
        usable = [value for value in values if isinstance(value, str) and value.strip()]
        if not usable:
            # Không đo được thì giữ mức bảo vệ cao nhất.
            labels[column] = "restricted"
            continue
        detected = sum(detect_pii(value) is not None for value in usable)
        labels[column] = "restricted" if detected >= threshold * len(usable) else "internal"
    return labels


def decide(principal: Principal | None, request: AccessRequest) -> Decision:
    """Nhận principal từ registry hoặc None và một AccessRequest.
    Trả Decision gồm allow, mã nguyên nhân và vùng tin cậy khi cho phép.
    Thiếu principal, sai danh tính hoặc thiếu vùng bị từ chối. Xét đúng thứ tự lý do.
    Ma trận 8 request fixture có 2 allow và 6 deny, trong đó agent NORTH yêu cầu SOUTH bị từ chối.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch7 s67–s82 và s97.
    """
    if principal is None:
        return Decision(False, "UNKNOWN_PRINCIPAL")
    if principal.role != _ALLOWED_ROLE:
        return Decision(False, "ROLE_DENIED")
    if request.action != _ALLOWED_ACTION:
        return Decision(False, "ACTION_DENIED")
    if request.resource != _ALLOWED_RESOURCE:
        return Decision(False, "RESOURCE_DENIED")
    # Vùng của principal là nguồn tin cậy. Request tự khai vùng khác thì từ chối,
    # và principal không có vùng thì không có phạm vi nào để cho phép.
    if principal.region is None or request.region != principal.region:
        return Decision(False, "REGION_DENIED")
    return Decision(True, "ALLOW_REGION", principal.region)


def read_orders(con: GatewayConnection, decision: Decision) -> list[dict]:
    """Nhận kết nối gateway và Decision từ PDP.
    Trả hàng của view agent dưới dạng danh sách dict.
    Deny hoặc không có vùng trả danh sách rỗng và không thực thi SQL.
    Khi cho phép: con.execute(_QUERY, [vùng]) trả cursor; cursor.description cho tên cột
    và cursor.fetchall() cho các hàng.
    Trong fixture, một allow NORTH trả 1 hàng 240.000 VND, một deny thực hiện 0 truy vấn.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch7 s67–s82 và s97.
    """
    if not decision.allow or decision.region is None:
        # Thoát trước khi gọi execute để nhánh deny thực sự có 0 lượt SQL.
        return []
    cursor = con.execute(_QUERY, [decision.region])
    columns = [column[0] for column in cursor.description]
    return [dict(zip(columns, row)) for row in cursor.fetchall()]
