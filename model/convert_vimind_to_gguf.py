#!/usr/bin/env python3
"""Convert a Hugging Face ViMind (LlamaForCausalLM) checkpoint to GGUF without patching llama.cpp."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser(description="Convert ViMind HF checkpoint to GGUF")
    parser.add_argument("model_dir", type=Path, help="Path to local Hugging Face ViMind snapshot directory")
    parser.add_argument("--outfile", type=Path, required=True, help="Output .gguf path")
    parser.add_argument("--outtype", choices=["f16", "f32", "bf16", "q8_0"], default="f16")
    parser.add_argument(
        "--llama-cpp-dir",
        type=Path,
        default=Path.home() / "tools" / "llama.cpp",
        help="Path to llama.cpp checkout containing convert_hf_to_gguf.py",
    )
    args = parser.parse_args()

    llama_cpp_dir = args.llama_cpp_dir.resolve()
    if not (llama_cpp_dir / "convert_hf_to_gguf.py").is_file():
        raise SystemExit(f"Missing convert_hf_to_gguf.py under {llama_cpp_dir}")

    sys.path.insert(0, str(llama_cpp_dir))
    sys.path.insert(0, str(llama_cpp_dir / "gguf-py"))

    import conversion.base as conv_base
    import convert_hf_to_gguf as converter

    orig_get_pre = conv_base.TextModel.get_vocab_base_pre

    def _patched_get_vocab_base_pre(self, tokenizer):  # type: ignore[no-untyped-def]
        try:
            return orig_get_pre(self, tokenizer)
        except NotImplementedError:
            # ViMind's custom 8192-vocab tokenizer uses standard ByteLevel regex pre-tokenization (gpt-2).
            return "gpt-2"

    conv_base.TextModel.get_vocab_base_pre = _patched_get_vocab_base_pre  # type: ignore[method-assign]

    args.outfile.parent.mkdir(parents=True, exist_ok=True)
    sys.argv = [
        str(llama_cpp_dir / "convert_hf_to_gguf.py"),
        str(args.model_dir.resolve()),
        "--outfile",
        str(args.outfile.resolve()),
        "--outtype",
        args.outtype,
    ]
    converter.main()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
