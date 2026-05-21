# ====== Batch Inference for DeeplabV3 (8 classes, 900x900) ======
# 对 screenshots 目录下每张图做语义分割，输出分割彩图 + seg_ratios.jsonl
"""
用法示例:
  python batch_inference_seg.py
  python batch_inference_seg.py --input_dir ./my_screenshots --output_dir ./my_screenshots_seg
"""
import os
import json
import argparse
import numpy as np
import torch
import torch.nn as nn
from pathlib import Path
from PIL import Image
from torchvision import models, transforms
from torchvision.models.segmentation import DeepLabV3_ResNet50_Weights
from torch.utils.data import Dataset, DataLoader
from tqdm import tqdm

# ----------------------------
# 0) 默认路径（相对本脚本所在目录）
# ----------------------------
SCRIPT_DIR = Path(__file__).resolve().parent
DEFAULT_IN_DIR   = SCRIPT_DIR / "screenshots_filtered_cropped_900x900"
DEFAULT_OUT_DIR = SCRIPT_DIR / "screenshots_filtered_cropped_900x900_seg"
DEFAULT_LABEL_COLORS = SCRIPT_DIR / "label_colors.json"
DEFAULT_WEIGHTS = SCRIPT_DIR / "best_model.pth"
DEFAULT_JSONL  = SCRIPT_DIR / "seg_ratios.jsonl"


class SimpleImageDataset(Dataset):
    """放在模块顶层，Windows 下 num_workers>0 时 DataLoader 需要可 pickle。"""
    def __init__(self, paths: list, transform):
        self.paths = paths
        self.transform = transform

    def __len__(self):
        return len(self.paths)

    def __getitem__(self, idx):
        path = self.paths[idx]
        img = Image.open(path).convert("RGB")
        tensor = self.transform(img)
        return tensor, path.name


def parse_args():
    p = argparse.ArgumentParser(description="DeeplabV3 批量推理：输入 screenshots 目录，输出分割图 + seg_ratios.jsonl")
    p.add_argument("--input_dir",  type=Path, default=DEFAULT_IN_DIR,  help="输入图片目录（screenshots）")
    p.add_argument("--output_dir", type=Path, default=DEFAULT_OUT_DIR, help="输出分割图目录")
    p.add_argument("--jsonl_path", type=Path, default=DEFAULT_JSONL,   help="输出 seg_ratios.jsonl 路径")
    p.add_argument("--weights_path", type=Path, default=DEFAULT_WEIGHTS, help="模型权重 best_model.pth")
    p.add_argument("--label_colors_file", type=Path, default=DEFAULT_LABEL_COLORS, help="label_colors.json 路径")
    p.add_argument("--batch_size", type=int, default=8, help="批大小")
    p.add_argument("--num_workers", type=int, default=0, help="DataLoader 进程数，0=主进程")
    p.add_argument("--no_resume", action="store_true", help="不续跑：忽略已有输出，全部重新跑（会覆盖）")
    args = p.parse_args()
    return args


def main():
    args = parse_args()
    in_dir   = args.input_dir
    out_dir  = args.output_dir
    jsonl_path = args.jsonl_path
    weights_path = args.weights_path
    label_colors_file = args.label_colors_file
    batch_size = args.batch_size
    num_workers = args.num_workers
    no_resume = args.no_resume

    if not in_dir.is_dir():
        raise SystemExit(f"输入目录不存在: {in_dir}")
    if not weights_path.is_file():
        raise SystemExit(f"权重文件不存在: {weights_path}")
    if not label_colors_file.is_file():
        raise SystemExit(f"label_colors 文件不存在: {label_colors_file}")

    out_dir.mkdir(parents=True, exist_ok=True)
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    pin_memory = torch.cuda.is_available()
    if torch.cuda.is_available():
        print(f"Using GPU: {torch.cuda.get_device_name(0)}")
    else:
        print("Using CPU (GPU not available). Install PyTorch with CUDA for faster inference.")

    # ----------------------------
    # 1) 模型：num_classes=8
    # ----------------------------
    num_classes = 8
    model = models.segmentation.deeplabv3_resnet50(
        weights=DeepLabV3_ResNet50_Weights.COCO_WITH_VOC_LABELS_V1
    )
    model.classifier[4] = nn.Conv2d(256, num_classes, kernel_size=1)

    ckpt = torch.load(weights_path, map_location=device)
    if isinstance(ckpt, dict) and "state_dict" in ckpt:
        state_dict = ckpt["state_dict"]
    elif isinstance(ckpt, dict) and "model" in ckpt:
        state_dict = ckpt["model"]
    else:
        state_dict = ckpt

    try:
        missing, unexpected = model.load_state_dict(state_dict, strict=False)
        print(f"[load] missing={len(missing)}, unexpected={len(unexpected)}")
    except RuntimeError as e:
        print("[load] direct load failed. Filter classifier and retry.\n", e)
        filtered = {
            k: v for k, v in state_dict.items()
            if not (k.startswith("classifier.") or k.startswith("aux_classifier."))
        }
        missing, unexpected = model.load_state_dict(filtered, strict=False)
        print(f"[load-filtered] missing={len(missing)}, unexpected={len(unexpected)}")

    model.to(device).eval()

    # ----------------------------
    # 2) 颜色映射 & 类别名
    # ----------------------------
    with open(label_colors_file, "r", encoding="utf-8") as f:
        label_colors_dict = json.load(f)

    class_names = list(label_colors_dict.keys())
    idx2color = [[0, 0, 0]] + [label_colors_dict[n]["rgb"] for n in class_names]
    idx2color = np.array(idx2color, dtype=np.uint8)

    # ----------------------------
    # 3) 待处理列表（断点续跑：跳过已有输出的图）
    # ----------------------------
    IMG_EXTS = {".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".webp"}
    all_paths = sorted([p for p in in_dir.iterdir() if p.suffix.lower() in IMG_EXTS])
    if no_resume:
        pending_paths = all_paths
        done_count = 0
        print("Mode: full run (--no_resume), processing all images.")
    else:
        pending_paths = [p for p in all_paths if not (out_dir / p.name).exists()]
        done_count = len(all_paths) - len(pending_paths)
        if done_count > 0:
            print(f"Resume: {done_count} already done, {len(pending_paths)} remaining.")
    if len(pending_paths) == 0:
        print("Nothing to do (all images already have output). Exiting.")
        return

    # ----------------------------
    # 4) 数据集 & DataLoader
    # ----------------------------
    preprocess = transforms.Compose([
        transforms.Resize((900, 900)),
        transforms.ToTensor(),
    ])

    dataset = SimpleImageDataset(pending_paths, preprocess)
    loader = DataLoader(
        dataset,
        batch_size=batch_size,
        shuffle=False,
        num_workers=num_workers,
        pin_memory=pin_memory,
        drop_last=False,
    )

    print(f"Images to process: {len(dataset)}")

    # ----------------------------
    # 5) 推理 + 保存分割图 + 写 seg_ratios（续跑时追加 JSONL）
    # ----------------------------
    def save_color_segmentation(pred_np: np.ndarray, save_path: Path):
        pred_np = np.clip(pred_np, 0, len(idx2color) - 1)
        color_map = idx2color[pred_np]
        Image.fromarray(color_map).save(save_path)

    def compute_ratios(pred_np: np.ndarray):
        total = pred_np.size
        counts = np.bincount(pred_np.ravel(), minlength=len(idx2color))
        ratios = counts / float(total + 1e-12)
        return {class_names[i - 1]: float(ratios[i]) for i in range(1, len(idx2color))}

    # 续跑时追加，否则覆盖（仅影响本次运行新写的行，已有输出不会重写）
    jsonl_mode = "a" if (not no_resume and done_count > 0) else "w"
    with open(jsonl_path, jsonl_mode, encoding="utf-8") as jf:
        with torch.no_grad():
            pbar = tqdm(loader, desc="Infer + Save + Ratio", total=len(loader))
            for batch_imgs, batch_names in pbar:
                batch_imgs = batch_imgs.to(device, non_blocking=True)
                out = model(batch_imgs)["out"]
                preds = out.argmax(dim=1).cpu().numpy()

                for pred_np, fname in zip(preds, batch_names):
                    out_path = out_dir / fname
                    save_color_segmentation(pred_np, out_path)
                    ratios = compute_ratios(pred_np)
                    rec = {"filename": fname, "ratios": ratios}
                    jf.write(json.dumps(rec, ensure_ascii=False) + "\n")

    print(f"Done. Seg images -> {out_dir}")
    print(f"Per-image ratios JSONL -> {jsonl_path}")


if __name__ == "__main__":
    main()
