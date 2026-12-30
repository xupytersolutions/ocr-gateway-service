import statistics

from app.modules.ocr.types import Box, LayoutBlock, OcrLine


def bbox_of(box: Box) -> tuple[float, float, float, float]:
    if not box:
        return (0.0, 0.0, 0.0, 0.0)
    xs = [point[0] for point in box]
    ys = [point[1] for point in box]
    return (min(xs), min(ys), max(xs), max(ys))


def _find_gutter(boxes: list[tuple[float, float, float, float]]) -> float | None:
    intervals = sorted((x0, x1) for x0, _, x1, _ in boxes)
    merged: list[list[float]] = []
    for start, end in intervals:
        if merged and start <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])
    best_gap = 32.0
    best_x: float | None = None
    for current, following in zip(merged, merged[1:], strict=False):
        gap = following[0] - current[1]
        if gap > best_gap:
            left = [b for b in boxes if b[2] <= current[1] + 1]
            right = [b for b in boxes if b[0] >= following[0] - 1]
            if left and right and len(left) + len(right) == len(boxes):
                best_gap = gap
                best_x = (current[1] + following[0]) / 2
    return best_x


def reading_order(lines: list[OcrLine]) -> list[int]:
    indexed = list(range(len(lines)))
    boxed = [i for i in indexed if lines[i].box]
    unboxed = [i for i in indexed if not lines[i].box]

    def sort_group(indices: list[int]) -> list[int]:
        if len(indices) < 2:
            return indices
        boxes = [bbox_of(lines[i].box) for i in indices]
        gutter = _find_gutter(boxes)
        if gutter is not None:
            left = [i for i in indices if bbox_of(lines[i].box)[2] <= gutter]
            right = [i for i in indices if bbox_of(lines[i].box)[0] > gutter]
            if left and right:
                return sort_group(left) + sort_group(right)
        heights = [b[3] - b[1] for b in boxes if b[3] > b[1]]
        tolerance = (statistics.median(heights) * 0.6) if heights else 10.0
        return sorted(
            indices,
            key=lambda i: (
                round(bbox_of(lines[i].box)[1] / max(tolerance, 1.0)),
                bbox_of(lines[i].box)[0],
            ),
        )

    return sort_group(boxed) + unboxed


def build_blocks(lines: list[OcrLine], page: int) -> list[LayoutBlock]:
    order = reading_order(lines)
    blocks: list[LayoutBlock] = []
    current: list[int] = []

    def flush() -> None:
        if not current:
            return
        boxes = [bbox_of(lines[i].box) for i in current]
        x0 = min(b[0] for b in boxes)
        y0 = min(b[1] for b in boxes)
        x1 = max(b[2] for b in boxes)
        y1 = max(b[3] for b in boxes)
        blocks.append(
            LayoutBlock(
                id=f"p{page}-b{len(blocks)}",
                page=page,
                text=" ".join(lines[i].text for i in current),
                bbox=[[x0, y0], [x1, y0], [x1, y1], [x0, y1]],
                confidence=sum(lines[i].score for i in current) / len(current),
                line_indices=list(current),
            )
        )
        current.clear()

    previous: tuple[float, float, float, float] | None = None
    for index in order:
        box = bbox_of(lines[index].box)
        if previous is not None and current:
            y_gap = box[1] - previous[3]
            height = max(previous[3] - previous[1], 1.0)
            x_drift = abs(box[0] - previous[0])
            if y_gap > height * 1.2 or x_drift > max(60.0, height * 2):
                flush()
        current.append(index)
        previous = box
    flush()
    return blocks
