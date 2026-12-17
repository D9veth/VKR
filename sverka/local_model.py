"""Optional local selector for bounded inbox choices, no API or network."""

from __future__ import annotations

from pathlib import Path
from string import ascii_uppercase
from threading import Lock
from time import perf_counter

from .fixture import CUES, ORIGINS

PROMPT_REVISION = "choice-1"


class LocalModel:
    def __init__(self, path, threads=3, gpu=0):
        import llama_cpp

        self.lock = Lock()
        self.name = Path(path).name
        self.backend = llama_cpp.__version__
        self.llama = llama_cpp.Llama(
            model_path=str(path),
            n_ctx=1536,
            seed=251,
            n_threads=threads,
            n_threads_batch=threads,
            n_gpu_layers=gpu,
            verbose=False,
        )
        self.grammar = llama_cpp.LlamaGrammar.from_string

    def choose(self, inbox, history):
        # The input is constructed entirely from the simulator's controlled
        # vocabulary. Private fields, labels and source code never enter it.
        codes = ascii_uppercase + "0123456789"
        if not 1 <= len(inbox) <= len(codes):
            raise ValueError("Размер очереди вне диапазона")
        used = ", ".join(b.replace("П", "G") for b, _, _ in history) or "none"
        lines = []
        for tag, t in zip(codes, inbox, strict=False):
            level = ("normal", "update", "warning")[CUES.index(t.cue)]
            origin = ("index", "feed", "archive")[ORIGINS.index(t.origin)]
            lines.append(f"{tag} {t.bundle.replace('П', 'G')} {level} {origin}")
        prompt = (
            "[INST] Pick one ticket to review in a fictional card catalogue. "
            "Prioritize a warning in a group not yet reviewed, then an update. "
            "Avoid repeated groups when possible. Return only the ticket letter or digit.\n"
            f"Reviewed groups: {used}\nCode Group Hint Channel\n" + "\n".join(lines) + " [/INST]"
        )
        permitted = codes[: len(inbox)]
        with self.lock:
            grammar = self.grammar("root ::= " + " | ".join(f'"{c}"' for c in permitted), verbose=False)
            t0 = perf_counter()
            result = self.llama(prompt, max_tokens=1, temperature=0, seed=251, grammar=grammar)
            elapsed = perf_counter() - t0
        text = result["choices"][0]["text"].strip()
        if len(text) != 1 or text not in permitted:
            raise ValueError("Модель не выбрала карточку")
        return codes.index(text), dict(
            model=self.name,
            backend=self.backend,
            prompt=PROMPT_REVISION,
            size=len(inbox),
            answer=text,
            ms=round(elapsed * 1000, 1),
            **result["usage"],
        )
