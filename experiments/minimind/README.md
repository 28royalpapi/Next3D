## NextAI MiniMind experiment

Status: isolated experiment branch. This is deliberately separate from the Qwen3.5 training route.

### Why this experiment exists

Kaggle's previous NextAI Qwen notebook submission remained queued through two long monitoring windows. This branch starts a second path rather than stopping project work while Kaggle capacity is unavailable.

### Upstream project

- Repository: https://github.com/jingyaogong/minimind
- License: Apache-2.0 (verify the exact upstream revision before redistributing copied files).
- Main model: MiniMind-3 dense, approximately 64M parameters.
- MoE model: approximately 198M total / 64M active parameters.
- Training stages documented upstream: pretraining, SFT, LoRA, DPO, RLAIF, and multi-turn Agentic RL.
- The workflow fetches the upstream source at run time rather than copying its code.

### Scope of this first run

The first job is intentionally a CPU engineering micro-pilot. It instantiates the official MiniMind-3 dense architecture, uses a small curated NextAI engineering seed dataset, performs real optimizer updates, saves a checkpoint, reloads it strictly, verifies finite weights and confirms that parameters changed. A separate Kaggle API status check runs in parallel.

This is a pipeline validation, not a claim that 20 steps or 30 seed records create a capable engineering model. A production candidate needs the full audited NextAI corpus, a staged pretraining/SFT plan, held-out tests, and validated CAD/BIM tool execution.

### Model compatibility decision

MiniMind's native trainer is coupled to its own model configuration, causal-LM implementation, and LoRA wrapper. The MiniMind maintainer has confirmed that other Transformers models can be loaded by modifying the model loader, but this alone does not prove that the native trainer is compatible with Qwen3.5.

Therefore, this pilot trains MiniMind as a distinct student. It does not convert, replace, or overwrite Qwen3.5 weights. A separate Qwen-compatible trainer adaptation must be tested against the actual Qwen3.5 layer modules and multimodal requirements before use.

### Promotion gates

Do not promote a MiniMind checkpoint unless it passes finite-loss and checkpoint-reload checks; held-out task evaluation against the untrained baseline; correct unit arithmetic and uncertainty handling; valid structured NextCAD / Next BIM action proposals; native application acceptance including save/reopen and undo; and reproducibility using a pinned upstream commit and dataset hashes.


Status-check correction: the Kaggle API secret expression is now passed as a native GitHub Actions secret expression without an escape prefix; a fresh run is required to verify the current kernel status.


## First pretrained MiniMind-3 GPU fine-tuning result — 7 December 2026

The first Kaggle fine-tune from the published `jingyaogong/minimind-3` checkpoint completed on **2 × Tesla T4 GPUs (14.56 GiB each)**. The run completed **120 optimizer updates** over 30 engineering seed records, with six held-out validation records. A 256 MB checkpoint was saved, reloaded, and used for a non-empty inference sanity check.

Measured losses:

- Training loss: **3.332 → 0.149**
- Validation loss: **3.047 → 3.503**

This is evidence that the pretrained model can be fine-tuned successfully on Kaggle T4 hardware. It is **not** a successful capability result: the validation loss increased while training loss fell, a strong warning of overfitting on the small seed set. Do not promote this checkpoint. The next experiment must use a much larger, more diverse engineering dataset, a more conservative learning rate/regularization schedule, and an untouched engineering evaluation set.

- Kaggle notebook: https://www.kaggle.com/code/habeeblateef/nextai-minimind-3-engineering-fine-tuning-pilot
- Evidence workflow: https://github.com/28royalpapi/Next3D/actions/runs/47777962883
- Exact metrics: `experiments/minimind/results/minimind3-kaggle-pilot-2026-12-07.json`
