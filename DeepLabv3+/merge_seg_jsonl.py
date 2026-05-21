from pathlib import Path


def main():
    base_dir = Path(__file__).resolve().parent

    # 匹配所有分片的 seg 结果（seg_ratios_XX.jsonl）
    parts = sorted(base_dir.glob("seg_ratios_*.jsonl"))
    if not parts:
        print("当前目录下没有找到 seg_ratios_*.jsonl 文件。")
        return

    output_path = base_dir / "seg_ratios_merged.jsonl"

    total_files = len(parts)
    print(f"共找到 {total_files} 个分片，将合并为: {output_path.name}")

    with output_path.open("w", encoding="utf-8") as f_out:
        for idx, part_path in enumerate(parts, start=1):
            with part_path.open("r", encoding="utf-8") as f_in:
                for line in f_in:
                    # 逐行写出，不改动 JSON 内容
                    if line.strip():
                        f_out.write(line.rstrip("\n") + "\n")

            # 简单进度显示
            print(f"\r已处理 {idx}/{total_files} 个文件 ({part_path.name})", end="", flush=True)

    print()  # 换行
    print(f"合并完成，输出文件: {output_path}")


if __name__ == "__main__":
    main()

