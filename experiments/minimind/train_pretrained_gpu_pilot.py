#!/usr/bin/env python3
"""Fine-tune the published MiniMind-3 checkpoint on the NextAI engineering seed set.

MiniMind-3 is exported on Hugging Face as a standard Qwen3ForCausalLM checkpoint.
This script fine-tunes that 63.9M-parameter model, rather than initializing random
weights. It uses full-parameter training because the model is small enough for a
single Kaggle T4. A small run is only a pipeline/quality pilot, not a production
engineering model.
"""
from __future__ import annotations
import argparse, json, math, os, random, time
from pathlib import Path

import torch
from torch.utils.data import Dataset, DataLoader
from transformers import AutoModelForCausalLM, AutoTokenizer

def read_jsonl(path: Path):
    rows=[]
    for line_no, line in enumerate(path.read_text(encoding="utf-8").splitlines(),1):
        if not line.strip():
            continue
        row=json.loads(line)
        if not isinstance(row.get("prompt"),str) or not isinstance(row.get("completion"),str):
            raise ValueError(f"{path}:{line_no}: expected prompt/completion strings")
        rows.append(row)
    if not rows:
        raise ValueError(f"No rows in {path}")
    return rows

class CompletionOnlyDataset(Dataset):
    def __init__(self, rows, tokenizer, max_length):
        self.items=[]
        for row in rows:
            messages=[{"role":"user","content":row["prompt"]}]
            prefix=tokenizer.apply_chat_template(
                messages, tokenize=True, add_generation_prompt=True
            )
            full=tokenizer.apply_chat_template(
                messages+[{"role":"assistant","content":row["completion"]}],
                tokenize=True, add_generation_prompt=False
            )
            if isinstance(prefix, dict): prefix=prefix["input_ids"]
            if isinstance(full, dict): full=full["input_ids"]
            if hasattr(prefix,"tolist"): prefix=prefix.tolist()
            if hasattr(full,"tolist"): full=full.tolist()
            prefix_ids=list(prefix)
            input_ids=list(full)
            # The generation prefix must be an exact prefix of the completed chat.
            if input_ids[:len(prefix_ids)] != prefix_ids:
                raise ValueError("MiniMind chat template prefix does not match full conversation.")
            if len(input_ids)>max_length:
                input_ids=input_ids[:max_length]
            supervised_start=min(len(prefix_ids),len(input_ids))
            if supervised_start>=len(input_ids):
                continue
            labels=[-100]*supervised_start+input_ids[supervised_start:]
            self.items.append((input_ids,labels))
        if not self.items:
            raise ValueError("All examples were truncated before assistant tokens.")
    def __len__(self): return len(self.items)
    def __getitem__(self,i): return self.items[i]

def collate(batch, pad_id):
    width=max(len(x[0]) for x in batch)
    ids=[]; labels=[]; masks=[]
    for input_ids,target in batch:
        pad=width-len(input_ids)
        ids.append(input_ids+[pad_id]*pad)
        labels.append(target+[-100]*pad)
        masks.append([1]*len(input_ids)+[0]*pad)
    return (
        torch.tensor(ids,dtype=torch.long),
        torch.tensor(labels,dtype=torch.long),
        torch.tensor(masks,dtype=torch.long),
    )

@torch.no_grad()
def evaluate(model, loader, device):
    model.eval()
    losses=[]
    for ids,labels,mask in loader:
        with torch.autocast(device_type="cuda",dtype=torch.float16):
            out=model(input_ids=ids.to(device),attention_mask=mask.to(device),labels=labels.to(device))
            loss=out.loss
        if loss is not None and torch.isfinite(loss):
            losses.append(float(loss.detach().float().cpu()))
    model.train()
    if not losses:
        raise RuntimeError("Validation produced no finite loss.")
    return sum(losses)/len(losses)

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--model-id",default="jingyaogong/minimind-3")
    ap.add_argument("--revision",default="f92512d4cd6142fa9acc0d6022375049a8974bf6")
    ap.add_argument("--train",default="experiments/minimind/seed_train.jsonl")
    ap.add_argument("--validation",default="experiments/minimind/seed_validation.jsonl")
    ap.add_argument("--output-dir",default="/kaggle/working/nextai-minimind-output")
    ap.add_argument("--steps",type=int,default=120)
    ap.add_argument("--max-length",type=int,default=256)
    ap.add_argument("--batch-size",type=int,default=2)
    ap.add_argument("--learning-rate",type=float,default=2e-5)
    ap.add_argument("--seed",type=int,default=20261207)
    args=ap.parse_args()

    if not torch.cuda.is_available():
        raise RuntimeError("GPU_REQUIRED: refusing to run the Kaggle fine-tune on CPU.")
    random.seed(args.seed); torch.manual_seed(args.seed); torch.cuda.manual_seed_all(args.seed)
    torch.backends.cuda.matmul.allow_tf32=True
    device=torch.device("cuda:0")
    print("MINIMIND_GPU=",torch.cuda.get_device_name(0),flush=True)
    print("GPU_COUNT=",torch.cuda.device_count(),flush=True)
    print("VRAM_GIB=",round(torch.cuda.get_device_properties(0).total_memory/1024**3,2),flush=True)

    tokenizer=AutoTokenizer.from_pretrained(args.model_id,revision=args.revision,use_fast=True)
    if tokenizer.pad_token_id is None:
        tokenizer.pad_token=tokenizer.eos_token
    model=AutoModelForCausalLM.from_pretrained(
        args.model_id,revision=args.revision,torch_dtype=torch.float32,
        low_cpu_mem_usage=True
    ).to(device)
    model.config.use_cache=False
    params=sum(p.numel() for p in model.parameters())
    train_rows=read_jsonl(Path(args.train)); val_rows=read_jsonl(Path(args.validation))
    train_ds=CompletionOnlyDataset(train_rows,tokenizer,args.max_length)
    val_ds=CompletionOnlyDataset(val_rows,tokenizer,args.max_length)
    pad_id=tokenizer.pad_token_id
    train_loader=DataLoader(train_ds,batch_size=args.batch_size,shuffle=True,
                            collate_fn=lambda b:collate(b,pad_id),pin_memory=True)
    val_loader=DataLoader(val_ds,batch_size=args.batch_size,shuffle=False,
                          collate_fn=lambda b:collate(b,pad_id),pin_memory=True)

    initial_val=evaluate(model,val_loader,device)
    watched=next(p for p in model.parameters() if p.requires_grad)
    before=watched.detach().float().flatten()[:4096].clone()
    optimizer=torch.optim.AdamW(model.parameters(),lr=args.learning_rate,weight_decay=0.01)
    scaler=torch.amp.GradScaler("cuda")
    losses=[]; step=0; start=time.time()
    while step<args.steps:
        for ids,labels,mask in train_loader:
            ids=ids.to(device,non_blocking=True)
            labels=labels.to(device,non_blocking=True)
            mask=mask.to(device,non_blocking=True)
            optimizer.zero_grad(set_to_none=True)
            with torch.autocast(device_type="cuda",dtype=torch.float16):
                out=model(input_ids=ids,attention_mask=mask,labels=labels)
                loss=out.loss
            if loss is None or not torch.isfinite(loss):
                raise RuntimeError(f"Non-finite training loss at step {step+1}")
            scaler.scale(loss).backward()
            scaler.unscale_(optimizer)
            torch.nn.utils.clip_grad_norm_(model.parameters(),1.0)
            scaler.step(optimizer); scaler.update()
            step+=1
            losses.append(float(loss.detach().float().cpu()))
            if step==1 or step%10==0 or step==args.steps:
                print(f"MINIMIND_OPTIMIZER_STEP={step} LOSS={losses[-1]:.6f}",flush=True)
            if step>=args.steps: break

    final_val=evaluate(model,val_loader,device)
    after=watched.detach().float().flatten()[:4096]
    delta=float(torch.linalg.vector_norm(after-before).cpu())
    if delta<=0:
        raise RuntimeError("Model weights did not change after fine-tuning.")
    outdir=Path(args.output_dir); outdir.mkdir(parents=True,exist_ok=True)
    model.config.use_cache=True
    model.save_pretrained(outdir,safe_serialization=True)
    tokenizer.save_pretrained(outdir)
    # Reload saved model config/weights and run a small inference sanity check.
    reloaded=AutoModelForCausalLM.from_pretrained(outdir,torch_dtype=torch.float16).to(device).eval()
    prompt="What should an engineering assistant verify before claiming a structural design is safe?"
    prompt_ids=tokenizer.apply_chat_template([{"role":"user","content":prompt}],tokenize=True,add_generation_prompt=True,return_tensors="pt").to(device)
    with torch.no_grad(),torch.autocast(device_type="cuda",dtype=torch.float16):
        generated=reloaded.generate(prompt_ids,max_new_tokens=48,do_sample=False)
    sample=tokenizer.decode(generated[0][prompt_ids.shape[-1]:],skip_special_tokens=True)
    if not sample.strip():
        raise RuntimeError("Saved fine-tuned model produced an empty response.")
    (outdir/"sample_output.txt").write_text(sample.strip()+"\n",encoding="utf-8")
    metrics={
      "base_model":args.model_id,
      "base_revision":args.revision,
      "architecture":"Qwen3ForCausalLM export of official MiniMind-3",
      "parameters":params,
      "training_mode":"full-parameter supervised fine-tuning from published MiniMind-3 checkpoint",
      "device":torch.cuda.get_device_name(0),
      "gpu_count_visible":torch.cuda.device_count(),
      "optimizer_steps":step,
      "train_records":len(train_ds),
      "validation_records":len(val_ds),
      "batch_size":args.batch_size,
      "max_sequence_length":args.max_length,
      "initial_validation_loss":initial_val,
      "final_validation_loss":final_val,
      "first_training_loss":losses[0],
      "last_training_loss":losses[-1],
      "watched_weight_delta_l2":delta,
      "checkpoint_files":[p.name for p in outdir.iterdir() if p.is_file()],
      "checkpoint_bytes":sum(p.stat().st_size for p in outdir.iterdir() if p.is_file()),
      "elapsed_seconds":round(time.time()-start,2),
      "production_readiness":"NOT ESTABLISHED — small seed-set pilot only; full audited corpus, held-out evaluation, and native CAD/BIM execution tests remain required."
    }
    (outdir/"metrics.json").write_text(json.dumps(metrics,indent=2)+"\n",encoding="utf-8")
    print("MINIMIND_FINE_TUNE_METRICS="+json.dumps(metrics,sort_keys=True),flush=True)

if __name__=="__main__":
    main()
