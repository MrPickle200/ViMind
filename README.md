<div align="center">

![Vimind](./web/assets/background.webp)

</div>

# Welcome to Vimind — a 176M language model trained from scratch

My initial purpose was to train a small model that can write code, solve math problems, and be fluent in both Vietnamese and English. At this time, most of the training data is in English, so I can't say whether Vimind knows anything about Vietnam (my hometown).

I built this project to learn more about what it takes to train a real language model from scratch, rather than just fine-tuning an existing one. Currently, I'm in the continual training phase of the process, hope I can make it to the end!

## Where you can find the newest updates
- This GitHub repo
- Kaggle: https://www.kaggle.com/models/daoviet/vimind
- Hugging Face: https://huggingface.co/MrPickle191/vimind

## Hardware

I mostly use Kaggle T4 GPUs and Colab T4 GPUs (I have extra credits for this thanks to an Antigravity Pro subscription), plus local development on an RTX 4050 6GB (my laptop). Because most of the training was done in the cloud, the notebooks I used might be a bit messy, so you can't launch them directly from your terminal.

## Installation

Python 3.12+ and an NVIDIA GPU with CUDA are recommended (required for `vllm`).

```bash
git clone https://github.com/MrPickle200/ViMind.git
cd ViMind

# Create and activate a virtual environment (using uv or python -m venv)
uv venv --python 3.12
source .venv/bin/activate      # Linux / macOS
# .venv\Scripts\activate       # Windows PowerShell

# Install dependencies
uv pip install -r requirements.txt

# (Optional) Download precompiled FlashInfer kernels for faster startup
vllm download-kernels
```

Whenever you open a new terminal, activate the environment before running commands:

```bash
source .venv/bin/activate
```

> **WSL2 Note:** If you keep the repository on a Windows drive (e.g. `/mnt/d/...`), place your virtual environment on the Linux filesystem instead of `/mnt/d/.../.venv` to avoid severe 9p filesystem I/O slowdowns when running `torch` and `vllm`:
> ```bash
> uv venv --python 3.12 ~/venvs/vimind
> source ~/venvs/vimind/bin/activate
> uv pip install -r requirements.txt
> ```

## Training Data

### Pretrain
Trained on [HuggingFaceTB/smollm-corpus](https://huggingface.co/datasets/HuggingFaceTB/smollm-corpus) (interleaved 50/50, `max_len=1024`):
- `fineweb-edu-dedup` (50%)
- `cosmopedia-v2` (50%)

### Continual Training
Weighted streaming mix (~524M tokens, `max_len=1024`) across math, code, and general knowledge:
- **Math (40%)**: [HuggingFaceTB/finemath](https://huggingface.co/datasets/HuggingFaceTB/finemath) (`finemath-4plus`)
- **Python Code (30%)**: [Ananda100/python-clean-codeparrot](https://huggingface.co/datasets/Ananda100/python-clean-codeparrot)
- **General / Replay (30%)**: [HuggingFaceTB/smollm-corpus](https://huggingface.co/datasets/HuggingFaceTB/smollm-corpus) (`fineweb-edu-dedup`)

## Chat Interface

I will build this after Instruction Tuning.
