from collections import defaultdict, deque

from lib.runevent import column_lineage_facet, dataset, to_wire
from lib.types import ColumnEdge, ColumnRef, DatasetRef, ImpactResult, RunContext

# Một run chỉ đóng góp cạnh khi có đúng hai sự kiện này, theo đúng thứ tự.
_SUCCESSFUL_RUN = ["START", "COMPLETE"]


def reachable(origin: ColumnRef, edges: set[ColumnEdge]) -> dict[ColumnRef, list[ColumnRef]]:
    """Cấp sẵn: duyệt theo chiều rộng, trả {cột tới được: đường đi từ origin}, kể cả origin."""
    neighbors = defaultdict(list)
    for edge in sorted(edges):
        neighbors[edge.source].append(edge.target)
    visited = {origin: [origin]}
    queue = deque([origin])
    while queue:
        node = queue.popleft()
        for child in neighbors[node]:
            if child not in visited:
                visited[child] = visited[node] + [child]
                queue.append(child)
    return visited


def build_run_event(context: RunContext, event_type: str, inputs: list[DatasetRef],
                    outputs: list[DatasetRef], column_edges: list[ColumnEdge]) -> dict:
    """Nhận ngữ cảnh run, loại sự kiện, danh sách dataset vào, ra và cạnh cấp cột.
    Trả đối tượng RunEvent hợp lệ theo schema OpenLineage kèm facet thích hợp.
    FAIL và START không công bố output thành công. Dataset thiếu version bỏ qua facet version.
    Một job thành công có 2 sự kiện chung runId, START và COMPLETE, với input có thể mang delta:14.
    Helper: dataset(ref) hoặc dataset(ref, column_lineage_facet(ref, column_edges)) và
    to_wire(context, event_type, inputs, outputs). dataset tự thêm facet version khi ref.version có giá trị.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch5 s45–s58, Ch7 s75–s77 và s96.
    """
    if event_type not in {"START", "COMPLETE", "FAIL"}:
        raise ValueError("Loại sự kiện lineage chưa được hỗ trợ")
    sources = [dataset(ref) for ref in sorted(inputs)]
    # Chỉ một lần chạy đã hoàn thành mới công bố output và ánh xạ cột. START chưa biết
    # kết quả, FAIL thì output không được tạo, nên báo cạnh ở đó sẽ dẫn người đọc đi
    # điều tra một bảng chưa tồn tại.
    targets = []
    if event_type == "COMPLETE":
        targets = [dataset(ref, column_lineage_facet(ref, column_edges)) for ref in sorted(outputs)]
    return to_wire(context, event_type, sources, targets)


def _observed_edges(events: list[dict], run_ids: set[str]) -> set[ColumnEdge]:
    """Gom cạnh cấp cột từ các run thuộc lô và đã hoàn thành."""
    runs: dict[str, list[dict]] = defaultdict(list)
    for event in events:
        identifier = event["run"]["runId"]
        if identifier in run_ids:
            runs[identifier].append(event)

    edges: set[ColumnEdge] = set()
    for group in runs.values():
        ordered = sorted(group, key=lambda event: event["eventTime"])
        if [event["eventType"] for event in ordered] != _SUCCESSFUL_RUN:
            continue
        if len({event["job"]["name"] for event in ordered}) != 1:
            continue
        for ref in ordered[-1]["outputs"]:
            facet = ref.get("facets", {}).get("columnLineage")
            if not facet:
                continue
            for field, mapping in facet["fields"].items():
                target = ColumnRef(ref["namespace"], ref["name"], field)
                for source in mapping["inputFields"]:
                    edges.add(ColumnEdge(
                        ColumnRef(source["namespace"], source["name"], source["field"]), target))
    return edges


def trace_impact(events: list[dict], origin: ColumnRef, run_ids: set[str],
                 expected_edges: set[ColumnEdge]) -> ImpactResult:
    """Nhận RunEvent, cột gốc, tập runId của lô và tập cạnh kỳ vọng.
    Trả ImpactResult(coverage, observed_edges, impacts, paths):
    coverage là chuỗi "n/m"; observed_edges là danh sách ColumnEdge không trùng, đã sắp xếp;
    impacts là {"serving.orders_agent/order_status": "CONFIRMED_IMPACT" hoặc "POSSIBLE_IMPACT"},
    khóa dạng "<dataset>/<field>", không gồm origin; paths cùng khóa, giá trị là list[ColumnRef].
    Hàm reachable ở trên đã cấp phần duyệt đồ thị.
    Bỏ run thiếu terminal thành công. Đồ thị có thể lặp cạnh hoặc có chu trình.
    Quan sát 2 trong 3 cạnh kỳ vọng cho độ phủ 2/3. Đường phụ thuộc cạnh thiếu chỉ có thể là POSSIBLE_IMPACT.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch5 s45–s58, Ch7 s75–s77 và s96.
    """
    observed = _observed_edges(events, run_ids)
    coverage = f"{len(expected_edges & observed)}/{len(expected_edges)}"

    # Một lượt chỉ trên cạnh quan sát được, một lượt bổ sung cạnh kỳ vọng. Cột chỉ tới
    # được ở lượt sau là cột mà kết luận còn phụ thuộc một sự kiện chưa ghi nhận.
    confirmed = reachable(origin, observed)
    possible = reachable(origin, observed | expected_edges)

    impacts: dict[str, str] = {}
    paths: dict[str, list[ColumnRef]] = {}
    for node, route in possible.items():
        if node == origin:
            continue
        key = f"{node.name}/{node.field}"
        impacts[key] = "CONFIRMED_IMPACT" if node in confirmed else "POSSIBLE_IMPACT"
        # Ưu tiên đường đã quan sát được; chỉ dùng đường có cạnh kỳ vọng khi chưa có.
        paths[key] = confirmed.get(node, route)

    return ImpactResult(coverage, sorted(observed), impacts, paths)
