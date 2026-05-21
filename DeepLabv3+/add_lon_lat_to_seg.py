import json
import re
from pathlib import Path


def build_osm_coord_map(houston_path: Path) -> dict[str, tuple[float, float]]:
    """从 houston_buildings.jsonl 构建 osm_id -> (lon, lat) 映射。"""
    mapping: dict[str, tuple[float, float]] = {}
    with houston_path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                continue

            osm_id = obj.get("osm_id")
            lon = obj.get("lon")
            lat = obj.get("lat")
            if osm_id is None or lon is None or lat is None:
                continue

            # 若同一个 osm_id 出现多次，只保留第一次（建筑级别坐标即可）
            if osm_id not in mapping:
                mapping[osm_id] = (lon, lat)

    return mapping


def main():
    cv_wv_dir = Path(__file__).resolve().parent
    root_dir = cv_wv_dir.parent

    houston_path = root_dir / "houston_buildings.jsonl"
    seg_input_path = cv_wv_dir / "seg_ratios_merged.jsonl"
    seg_output_path = cv_wv_dir / "seg_ratios_with_coords.jsonl"

    if not houston_path.exists():
        raise SystemExit(f"找不到 houston_buildings.jsonl: {houston_path}")
    if not seg_input_path.exists():
        raise SystemExit(f"找不到 seg_ratios_merged.jsonl: {seg_input_path}")

    print("正在构建经纬度索引 (osm_id -> lon, lat)...")
    osm_to_coord = build_osm_coord_map(houston_path)
    print(f"索引完成，共 {len(osm_to_coord)} 个建筑。")

    # 匹配文件名中的 osm_id（形如 building_33305）
    pattern = re.compile(r"(building_\d+)")

    total_lines = sum(1 for _ in seg_input_path.open("r", encoding="utf-8"))
    print(f"开始处理 seg 文件，共 {total_lines} 行...")

    with seg_input_path.open("r", encoding="utf-8") as f_in, seg_output_path.open(
        "w", encoding="utf-8"
    ) as f_out:
        for idx, line in enumerate(f_in, start=1):
            line_stripped = line.strip()
            if not line_stripped:
                continue
            try:
                obj = json.loads(line_stripped)
            except json.JSONDecodeError:
                continue

            filename = obj.get("filename", "")
            match = pattern.search(filename)
            if match:
                osm_id = match.group(1)  # e.g. building_33305
                coord = osm_to_coord.get(osm_id)
                if coord is not None:
                    lon, lat = coord
                    obj["lon"] = lon
                    obj["lat"] = lat

            f_out.write(json.dumps(obj, ensure_ascii=False) + "\n")

            # 简单进度：每处理 10000 行更新一次
            if idx % 10000 == 0 or idx == total_lines:
                percent = idx / total_lines * 100
                print(f"\r已处理 {idx}/{total_lines} 行 ({percent:6.2f}%)", end="", flush=True)

    print()
    print(f"处理完成，写出文件: {seg_output_path}")


if __name__ == "__main__":
    main()

