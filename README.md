<div align="center">

![Vimind](./web/assets/background.webp)

</div>

# Welcome to Vimind — a 176M language model trained from scratch

My initial purpose was to train a small model that can write code, solve math problems, and be fluent in both Vietnamese and English. At this time, most of the training data is in English, so I can't say whether Vimind knows anything about Vietnam (my hometown).

I built this project to learn more about what it takes to train a real language model from scratch, rather than just fine-tuning an existing one. The model has completed all three training stages (Pre-training, Continual Pre-training, and Supervised Fine-Tuning) and has been evaluated with `lm-evaluation-harness` (see [`model/notebook/benchmark-result.ipynb`](./model/notebook/benchmark-result.ipynb)).

## Where you can find the newest updates
- This GitHub repo
- Technical report: https://www.alphaxiv.org/abs/2612.vimind-language-model-commodity-hardware
- Kaggle: https://www.kaggle.com/models/daoviet/vimind
- Hugging Face: https://huggingface.co/MrPickle191/vimind

## Hardware

I mostly use Kaggle T4 GPUs and Colab T4 GPUs (I have extra credits for this thanks to an Antigravity Pro subscription), plus local development on an RTX 4050 6GB (my laptop). Because most of the training was done in the cloud, the notebooks I used might be a bit messy, so you can't launch them directly from your terminal.

## Installation

Python 3.12+ is recommended. Local and cloud serving both use `llama.cpp` (`llama-server`), so no GPU or `vllm` is required to serve `vimind-176m`.

```bash
git clone https://github.com/MrPickle200/ViMind.git
cd ViMind

# Create and activate a virtual environment (using uv or python -m venv)
uv venv --python 3.12
source .venv/bin/activate      # Linux / macOS
# .venv\Scripts\activate       # Windows PowerShell

# Install dependencies
uv pip install -r requirements.txt
```

Whenever you open a new terminal, activate the environment before running commands:

```bash
source .venv/bin/activate
```

> **WSL2 Note:** If you keep the repository on a Windows drive (e.g. `/mnt/d/...`), place your virtual environment, `llama.cpp` build, and `.gguf` weights on the Linux filesystem instead of `/mnt/d/...` to avoid severe 9p filesystem I/O slowdowns:
> ```bash
> uv venv --python 3.12 ~/venvs/vimind
> source ~/venvs/vimind/bin/activate
> uv pip install -r requirements.txt
> ```

## Training Data

Total training budget: **~5.18B tokens** across three stages (`max_len=1024`; SFT token counts marked `*` are estimated from the training mixture and step counts, matching [`model/notebook/benchmark-result.ipynb`](./model/notebook/benchmark-result.ipynb)).

### Pre-training (~2.47B tokens, 37,642 steps)
Trained on [HuggingFaceTB/smollm-corpus](https://huggingface.co/datasets/HuggingFaceTB/smollm-corpus) (interleaved 50/50):
- `fineweb-edu-dedup` (50%)
- `cosmopedia-v2` (50%)

### Continual Pre-training (~2.48B tokens, 25,218 steps)
Weighted streaming mix across math, Python code, and general knowledge replay:
- **Math (40%)**: [HuggingFaceTB/finemath](https://huggingface.co/datasets/HuggingFaceTB/finemath) (`finemath-4plus`, `infiwebmath-4plus`)
- **Code / Python (30%)**: [OpenCoder-LLM/opc-annealing-corpus](https://huggingface.co/datasets/OpenCoder-LLM/opc-annealing-corpus) (`synthetic_qa`, `algorithmic_corpus`) and [Ananda100/python-clean-codeparrot](https://huggingface.co/datasets/Ananda100/python-clean-codeparrot)
- **General / Replay (30%)**: [HuggingFaceTB/smollm-corpus](https://huggingface.co/datasets/HuggingFaceTB/smollm-corpus) (`fineweb-edu-dedup`)

### Instruction Tuning / SFT (~225M* tokens, 4,500 cumulative steps)
Two sequential SFT runs using Alpaca-style chat formatting (`### System:` / `### User:` / `### Assistant:`) and assistant-only loss masking (`ignore_index=-100`):
- **Run 1 / V1 (3,500 steps, ~185M* tokens)**: `SmolTalk` (35%), [meta-math/MetaMathQA](https://huggingface.co/datasets/meta-math/MetaMathQA) (35%), [iamtarun/python_code_instructions_18k_alpaca](https://huggingface.co/datasets/iamtarun/python_code_instructions_18k_alpaca) (30%)
- **Run 2 / V2 (1,000 steps, ~40M* tokens; logged as V3 in notebooks after an aborted V2 run)**: `SmolTalk` (25%), `MetaMathQA` (25%), `Python Alpaca` (25%), `Math-IIO-68K` (15%), `IDENTITY_DATA` (10%)

## Chat Interface

<div align="center">

![ViMind Chat Demo](./web/assets/demo.gif)

</div>

A FastAPI-powered web chat UI is available under [`web/`](./web/) (`web/server.py`, `web/llama_client.py`, and static assets in `web/static/`), supporting both Light and Dark themes, bilingual Vietnamese/English UI, conversation history in `localStorage`, SSE streaming, sampling controls (`temperature`, `top_p`, `top_k`, `repetition_penalty`, `max_tokens`), and admin-managed dynamic inference URLs with SSRF validation.

### 1. Run in Mock Mode (no GPU / llama-server required)

```bash
python3 web/server.py
```

Open `http://127.0.0.1:8080`. By default, the gateway runs in **Mock Data** mode without exposing any backend URL or API key to regular clients.

### 2. Run with Unified `llama.cpp` (`llama-server`)

Use the local helper script [`web/start_local.sh`](./web/start_local.sh) to launch both `llama-server` (port `8000`, with API key auth) and the FastAPI web gateway (port `8080`):

```bash
export GGUF_MODEL_PATH="$HOME/models/vimind-176m-f16.gguf"
export LLAMA_SERVER_BIN="$HOME/tools/llama.cpp/build/bin/llama-server"
export VIMIND_INFERENCE_API_KEY="change-me-local-secret"
export VIMIND_ADMIN_TOKEN="change-me-admin-token"
bash web/start_local.sh
```

Or start `llama-server` and `web/server.py` separately:

```bash
llama-server \
  -m "$GGUF_MODEL_PATH" \
  -c 1024 \
  --host 127.0.0.1 \
  --port 8000 \
  --alias vimind-176m \
  --api-key "$VIMIND_INFERENCE_API_KEY"

export VIMIND_BACKEND=llama
export VIMIND_INFERENCE_URL=http://127.0.0.1:8000/v1
export VIMIND_INFERENCE_API_KEY="your-secret-key"
export VIMIND_ALLOW_PRIVATE_INFERENCE_URL=1   # local dev only; keep 0 in production (HTTPS-only + SSRF guard)
export VIMIND_ADMIN_TOKEN="your-admin-token"
python3 web/server.py
```
