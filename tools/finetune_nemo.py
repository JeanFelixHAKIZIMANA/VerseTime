"""Fine-tune NVIDIA's Kinyarwanda Conformer-CTC on Umurongo recordings, then
export it to ONNX (+ int8) for the app. Needs a GPU: Kaggle or Colab (free T4) works.

    pip install "nemo_toolkit[asr]" onnx onnxruntime "onnx-asr[cpu]"
    python tools/finetune_nemo.py --data /kaggle/input/umurongo-train/umurongo-train.zip --out out

--data is the zip from tools/build_training_set.py (or a folder with it unpacked).
Optional --general-manifest adds general Kinyarwanda speech (e.g. Common Voice)
so the model keeps what it knew; strongly advised once you train more than a
few epochs.

Writes to --out:
    finetuned.nemo                the fine-tuned checkpoint (keep it, train further from it with --init)
    rw-conformer-ctc/             model.onnx, model.int8.onnx, vocab.txt, config.json for the app
    report.txt                    word error rate and verse-reference accuracy, before vs after
"""
from __future__ import annotations

import argparse
import json
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def unpack(data: Path, work: Path) -> Path:
    if data.is_dir() and (data / "train_manifest.json").exists():
        return data
    zips = [data] if data.suffix == ".zip" else sorted(data.glob("*.zip"))
    if not zips:
        sys.exit(f"no training zip or manifests in {data}")
    work.mkdir(parents=True, exist_ok=True)
    zipfile.ZipFile(zips[0]).extractall(work)
    return work


def absolute_manifest(src: Path, base: Path, dst: Path) -> Path:
    """NeMo wants absolute audio paths."""
    with open(src, encoding="utf-8") as f, open(dst, "w", encoding="utf-8") as g:
        for line in f:
            if line.strip():
                r = json.loads(line)
                p = Path(r["audio_filepath"])
                r["audio_filepath"] = str(p if p.is_absolute() else (base / p).resolve())
                g.write(json.dumps(r, ensure_ascii=False) + "\n")
    return dst


def read_manifest(p: Path) -> list[dict]:
    return [json.loads(x) for x in open(p, encoding="utf-8") if x.strip()]


def evaluate(model, manifest: Path, batch: int = 16) -> dict:
    """WER, plus how often the verse reference the app finds is right."""
    from nemo.collections.asr.metrics.wer import word_error_rate
    from umurongo.refparser import find_references
    rows = read_manifest(manifest)
    if not rows:
        return {}
    model.eval()
    hyps = model.transcribe([r["audio_filepath"] for r in rows], batch_size=batch, verbose=False)
    if isinstance(hyps, tuple):
        hyps = hyps[0]
    hyps = [h.text if hasattr(h, "text") else str(h) for h in hyps]

    def refs(t):
        return [(r.osis, r.chapter, r.verse, r.verse_end) for r in find_references(t)[0]]

    with_ref = [(r, h) for r, h in zip(rows, hyps) if r.get("ref")]
    ok = sum(refs(h) == refs(r["text"]) for r, h in with_ref)
    bad = [(r["text"], h) for r, h in with_ref if refs(h) != refs(r["text"])]
    return {"wer": round(100 * word_error_rate(hyps, [r["text"] for r in rows]), 2),
            "ref_accuracy": round(100 * ok / len(with_ref), 1) if with_ref else None,
            "n": len(rows), "n_refs": len(with_ref), "examples_wrong": bad[:15]}


def export_onnx(model, out: Path) -> None:
    from onnxruntime.quantization import QuantType, quantize_dynamic
    out.mkdir(parents=True, exist_ok=True)
    model.preprocessor.featurizer.dither = 0.0
    model.preprocessor.featurizer.pad_to = 0
    model.eval()
    model.cpu().export(str(out / "model.onnx"))
    tokens = list(model.tokenizer.vocab) if hasattr(model, "tokenizer") else list(model.decoder.vocabulary)
    with open(out / "vocab.txt", "w", encoding="utf-8") as f:
        for i, tok in enumerate([*tokens, "<blk>"]):
            f.write(f"{tok} {i}\n")
    (out / "config.json").write_text(json.dumps(
        {"model_type": "nemo-conformer-ctc", "features_size": 80, "subsampling_factor": 4}))
    quantize_dynamic(str(out / "model.onnx"), str(out / "model.int8.onnx"), weight_type=QuantType.QUInt8)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", required=True, help="umurongo-train.zip, or a folder holding it / its contents")
    ap.add_argument("--out", default="out")
    ap.add_argument("--init", default="nvidia/stt_rw_conformer_ctc_large",
                    help="start from this pretrained name or a .nemo file (e.g. an earlier finetuned.nemo)")
    ap.add_argument("--general-manifest", default="",
                    help="NeMo manifest of general Kinyarwanda speech mixed into training (absolute paths)")
    ap.add_argument("--epochs", type=int, default=30)
    ap.add_argument("--batch", type=int, default=16)
    ap.add_argument("--lr", type=float, default=5e-5)
    ap.add_argument("--freeze-layers", type=int, default=6,
                    help="keep the first N of the 18 encoder layers fixed (less forgetting with little data)")
    ap.add_argument("--no-export", action="store_true")
    a = ap.parse_args()

    import torch
    from omegaconf import OmegaConf, open_dict
    try:
        import lightning.pytorch as pl
    except ImportError:  # older NeMo
        import pytorch_lightning as pl
    import nemo.collections.asr as nemo_asr

    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    data = unpack(Path(a.data), out / "data")
    man = {k: absolute_manifest(data / f"{k}_manifest.json", data, out / f"{k}.json") for k in ("train", "val", "test")}
    train_files = [str(man["train"])] + ([a.general_manifest] if a.general_manifest else [])
    n_train = len(read_manifest(man["train"]))
    print(f"train clips: {n_train}  val: {len(read_manifest(man['val']))}  test: {len(read_manifest(man['test']))}")

    if a.init.endswith(".nemo"):
        model = nemo_asr.models.ASRModel.restore_from(a.init)
    else:
        model = nemo_asr.models.ASRModel.from_pretrained(a.init)
    gpu = torch.cuda.is_available()
    if gpu:
        model = model.cuda()

    report = {"before": {k: evaluate(model, man[k], a.batch) for k in ("val", "test")}}
    print("before:", json.dumps({k: {kk: vv for kk, vv in v.items() if kk != "examples_wrong"}
                                 for k, v in report["before"].items()}))

    def ds(files, shuffle):
        return OmegaConf.create({
            "manifest_filepath": files if len(files) > 1 else files[0], "sample_rate": 16000,
            "batch_size": a.batch, "shuffle": shuffle, "num_workers": 2, "pin_memory": True,
            "max_duration": 30.0, "min_duration": 0.3, "trim_silence": False, "use_start_end_token": False})

    with open_dict(model.cfg):
        model.cfg.train_ds = ds(train_files, True)
        model.cfg.validation_ds = ds([str(man["val"])], False)
        model.cfg.optim = OmegaConf.create({
            "name": "adamw", "lr": a.lr, "betas": [0.9, 0.98], "weight_decay": 1e-3,
            "sched": {"name": "CosineAnnealing", "warmup_ratio": 0.1, "min_lr": a.lr / 20}})
    trainer = pl.Trainer(
        devices=1, accelerator="gpu" if gpu else "cpu", max_epochs=a.epochs,
        precision="16-mixed" if gpu else 32, accumulate_grad_batches=max(1, 32 // a.batch),
        log_every_n_steps=5, enable_checkpointing=False, logger=False, check_val_every_n_epoch=5,
        gradient_clip_val=1.0)
    model.set_trainer(trainer)
    model.setup_training_data(model.cfg.train_ds)
    model.setup_validation_data(model.cfg.validation_ds)
    model.setup_optimization(model.cfg.optim)

    if a.freeze_layers:
        model.encoder.pre_encode.requires_grad_(False)
        for layer in model.encoder.layers[:a.freeze_layers]:
            layer.requires_grad_(False)
        print(f"froze subsampling + first {a.freeze_layers} encoder layers")

    trainer.fit(model)
    model.save_to(str(out / "finetuned.nemo"))

    if gpu:
        model = model.cuda()
    report["after"] = {k: evaluate(model, man[k], a.batch) for k in ("val", "test")}
    lines = []
    for k in ("val", "test"):
        b, f = report["before"][k], report["after"][k]
        if b:
            lines.append(f"{k}: WER {b['wer']}% -> {f['wer']}%   verse refs right {b['ref_accuracy']}% -> "
                         f"{f['ref_accuracy']}%   ({f['n']} clips, {f['n_refs']} with a reference)")
    lines.append("\nStill wrong after training (said -> heard):")
    lines += [f"  {t}  ->  {h}" for t, h in report["after"]["test"].get("examples_wrong", [])]
    (out / "report.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (out / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print("\n".join(lines))

    if not a.no_export:
        export_onnx(model, out / "rw-conformer-ctc")
        print(f"\nCopy {out / 'rw-conformer-ctc'} to the church laptop (models/rw-conformer-ctc, "
              "after keeping a copy of the old one).")


if __name__ == "__main__":
    main()
