"""Plain Hugging Face Transformers generation (PyTorch). Used for baselines and quantization evals."""
from __future__ import annotations

import threading
import time

from text2sql.llm.base import GenResult


class HFGenerator:
    def __init__(self, model_path: str, max_new_tokens: int = 256, load_in_4bit: bool = False):
        import torch
        from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig

        self.torch = torch
        self.max_new_tokens = max_new_tokens
        self.tok = AutoTokenizer.from_pretrained(model_path)
        kwargs: dict = {"device_map": "auto"}
        if load_in_4bit:
            kwargs["quantization_config"] = BitsAndBytesConfig(
                load_in_4bit=True,
                bnb_4bit_quant_type="nf4",
                bnb_4bit_compute_dtype=torch.float16,
            )
        else:
            kwargs["torch_dtype"] = torch.float16 if torch.cuda.is_available() else torch.float32
        self.model = AutoModelForCausalLM.from_pretrained(model_path, **kwargs)
        self.model.eval()
        self._lock = threading.Lock()  # one generate() at a time, like a naive server

    def generate(self, messages: list[dict]) -> GenResult:
        prompt = self.tok.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
        inputs = self.tok(prompt, return_tensors="pt").to(self.model.device)
        with self._lock:
            t0 = time.perf_counter()
            with self.torch.no_grad():
                out = self.model.generate(
                    **inputs,
                    max_new_tokens=self.max_new_tokens,
                    do_sample=False,
                    pad_token_id=self.tok.eos_token_id,
                )
            dt = time.perf_counter() - t0
        new = out[0][inputs["input_ids"].shape[1] :]
        text = self.tok.decode(new, skip_special_tokens=True)
        return GenResult(text, dt, int(inputs["input_ids"].shape[1]), int(new.shape[0]))
