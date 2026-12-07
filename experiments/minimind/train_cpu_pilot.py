#!/usr/bin/env python3
"""Small CPU smoke-training run for the official MiniMind-3 architecture.

This is a pipeline test, not a production engineering model or a substitute for
full training on the audited NextAI corpus.
"""
from __future__ import annotations
import argparse, json, os, random, sys, time
from pathlib import Path

import torch
from torch.utils.data import Dataset, DataLoader
from transformers import AutoTokenizer

def read_jsonl(path: Path):
    rows=[]
    for line_no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        row=json.loads(line)
        if not isinstance(row.get("prompt"), str) or not isinstance(row.get("completion"), str):
            raise ValueError(f"{path}:{line_no}: expected prompt and completion strings")
        rows.append(row)
    if not rows:
        raise ValueError(f"No records found in {path}")
    return rows

class EngineeringSFT(Dataset):
    def __init__(self, rows, tokenizer, max_length):
        self.items=[]
        bos=tokenizer.bos_token or "<|im_start|>"
        eos=tokenizer.eos_token or "<|im_end|>"
        pad_id=tokenizer.pad_token_id if tokenizer.pad_token_id is not None else 0
        for row in rows:
            prefix=f"{bos}user\n{row['prompt']}{eos}\n{bos}assistant\n"
            target=f"{row['completion']}{eos}"
            prefix_ids=tokenizer.encode(prefix, add_special_tokens=False)
            target_ids=tokenizer.encode(target, add_special_tokens=False)
            ids=(prefix_ids+target_ids)[:max_length]
            if len(ids) < 3:
                continue
            supervised_start=min(len(prefix_ids), len(ids))
            labels=[-100]*supervised_start + ids[supervised_start:]
            labels=labels[:len(ids)]
            attention=[1]*len(ids)
            pad=max_length-len(ids)
            ids += [pad_id]*pad
            labels += [-100]*pad
            attention += [0]*pad
            if all(x == -100 for x in labels[1:]):
                raise ValueError("An example has no supervised assistant tokens")
            self.items.append((
                torch.tensor(ids, dtype=torch.long),
                torch.tensor(labels, dtype=torch.long),
                torch.tensor(attention, dtype=torch.long)
            ))
        if not self.items:
            raise ValueError("All records were truncated or empty")
    def __len__(self): return len(self.items)
    def __getitem__(self, index): return self.items[index]

@torch.no_grad()
def evaluate(model, loader, device):
    model.eval()
    vals=[]
    for input_ids, labels, mask in loader:
        out=model(input_ids.to(device), attention_mask=mask.to(device), labels=labels.to(device))
        if out.loss is not None and torch.isfinite(out.loss):
            vals.append(float(out.loss.detach().cpu()))
    model.train()
    return sum(vals)/len(vals) if vals else None

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--minimind-root", required=True)
    ap.add_argument("--train", default="experiments/minimind/seed_train.jsonl")
    ap.add_argument("--validation", default="experiments/minimind/seed_validation.jsonl")
    ap.add_argument("--output-dir", default="artifacts/minimind-cpu-pilot")
    ap.add_argument("--steps", type=int, default=20)
    ap.add_argument("--max-length", type=int, default=128)
    ap.add_argument("--seed", type=int, default=20261207)
    args=ap.parse_args()

    root=Path(args.minimind_root).resolve()
    sys.path.insert(0, str(root))
    from model.model_minimind import MiniMindConfig, MiniMindForCausalLM

    random.seed(args.seed); torch.manual_seed(args.seed)
    torch.set_num_threads(max(1, min(2, os.cpu_count() or 1)))
    device=torch.device("cpu")
    tokenizer=AutoTokenizer.from_pretrained(str(root/"model"), use_fast=True)
    vocab_size=len(tokenizer)
    if vocab_size <= 100:
        raise RuntimeError(f"Unexpected tokenizer vocabulary size: {vocab_size}")
    config=MiniMindConfig(vocab_size=vocab_size, max_position_embeddings=max(256,args.max_length))
    model=MiniMindForCausalLM(config).to(device)

    train_rows=read_jsonl(Path(args.train))
    val_rows=read_jsonl(Path(args.validation))
    train_ds=EngineeringSFT(train_rows, tokenizer, args.max_length)
    val_ds=EngineeringSFT(val_rows, tokenizer, args.max_length)
    train_loader=DataLoader(train_ds, batch_size=1, shuffle=True)
    val_loader=DataLoader(val_ds, batch_size=1, shuffle=False)
    params=sum(p.numel() for p in model.parameters())
    before=next(model.parameters()).detach().clone()

    initial_val=evaluate(model, val_loader, device)
    optimizer=torch.optim.AdamW(model.parameters(), lr=1e-4, weight_decay=0.01)
    history=[]
    step=0
    start=time.time()
    while step < args.steps:
        for input_ids, labels, mask in train_loader:
            optimizer.zero_grad(set_to_none=True)
            out=model(input_ids.to(device), attention_mask=mask.to(device), labels=labels.to(device))
            loss=out.loss + (out.aux_loss if out.aux_loss is not None else 0.0)
            if not torch.isfinite(loss):
                raise RuntimeError(f"Non-finite loss at optimizer step {step+1}")
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            optimizer.step()
            step += 1
            history.append(float(loss.detach().cpu()))
            print(f"MINIMIND_STEP={step} LOSS={history[-1]:.6f}", flush=True)
            if step >= args.steps:
                break

    final_val=evaluate(model, val_loader, device)
    changed=not torch.equal(before, next(model.parameters()).detach())
    if not changed:
        raise RuntimeError("Model weights did not change after optimizer updates")
    outdir=Path(args.output_dir); outdir.mkdir(parents=True, exist_ok=True)
    checkpoint=outdir/"minimind3-nextai-cpu-pilot.pth"
    torch.save({k:v.detach().cpu().half() for k,v in model.state_dict().items()}, checkpoint)
    reloaded=MiniMindForCausalLM(config)
    state=torch.load(checkpoint, map_location="cpu", weights_only=True)
    incompatible=reloaded.load_state_dict(state, strict=True)
    if incompatible.missing_keys or incompatible.unexpected_keys:
        raise RuntimeError(f"Checkpoint mismatch: {incompatible}")
    if any(not torch.isfinite(v.float()).all() for v in state.values() if torch.is_floating_point(v)):
        raise RuntimeError("Checkpoint contains non-finite weights")

    metrics={
      "model_family":"MiniMind-3",
      "model_parameters":params,
      "architecture":"official MiniMind-3 dense default configuration",
      "training_mode":"from-scratch supervised engineering micro-pilot",
      "device":"CPU",
      "optimizer_steps":step,
      "train_records":len(train_ds),
      "validation_records":len(val_ds),
      "max_sequence_length":args.max_length,
      "initial_validation_loss":initial_val,
      "final_validation_loss":final_val,
      "first_training_loss":history[0],
      "last_training_loss":history[-1],
      "weights_changed":changed,
      "checkpoint":checkpoint.name,
      "checkpoint_bytes":checkpoint.stat().st_size,
      "elapsed_seconds":round(time.time()-start,2),
      "production_readiness":"NOT ESTABLISHED — this short CPU run validates the pipeline only; full corpus training and held-out engineering evaluation remain required."
    }
    (outdir/"metrics.json").write_text(json.dumps(metrics, indent=2)+"\n", encoding="utf-8")
    print("MINIMIND_METRICS="+json.dumps(metrics, sort_keys=True), flush=True)

if __name__=="__main__":
    main()
