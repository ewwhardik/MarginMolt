"""Pinned, local natural-language inference. The model has no tools."""
import hashlib
import re
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

import numpy as np
import onnxruntime as ort
import requests
from filelock import FileLock
from tokenizers import Tokenizer

REV = "8b0ea66ab7b190bba77418ba03b67d69cfc9a1ee"
FILES = {
    "tokenizer.json": "d241a60d5e8f04cc1b2b3e9ef7a4921b27bf526d9f6050ab90f9267a1f9e5c66",
    "onnx/model_quantized.onnx": "1dc36bc1f41b1d1da9e8f28f69f8dc6fa316410b2cde057756ddfb7083a48021",
}
PROMPTS = {
    "dependent": "The author uses the study's results as evidence for a claim.",
    "historical": "The author discusses the fact that the paper was retracted.",
}


def model_files():
    root = Path(os.getenv("LOCALAPPDATA") or Path.home() / ".cache") / "MarginMolt" / REV
    root.mkdir(parents=True, exist_ok=True)
    with FileLock(root / "download.lock", timeout=120):
        for remote, digest in FILES.items():
            path = root / Path(remote).name
            if path.exists() and hashlib.sha256(path.read_bytes()).hexdigest() == digest:
                continue
            with NamedTemporaryFile(dir=root, delete=False) as tmp:
                temp = Path(tmp.name)
            try:
                url = f"https://huggingface.co/Xenova/mobilebert-uncased-mnli/resolve/{REV}/{remote}"
                with requests.get(url, stream=True, timeout=30) as response, temp.open("wb") as output:
                    response.raise_for_status()
                    for chunk in response.iter_content(65536):
                        output.write(chunk)
                if hashlib.sha256(temp.read_bytes()).hexdigest() != digest:
                    raise ValueError("Model asset checksum mismatch")
                os.replace(temp, path)
            finally:
                temp.unlink(missing_ok=True)
    return root


class Reader:
    def __init__(self):
        root = model_files()
        self.tokenizer = Tokenizer.from_file(str(root / "tokenizer.json"))
        options = ort.SessionOptions()
        options.intra_op_num_threads = 2
        self.session = ort.InferenceSession(str(root / "model_quantized.onnx"), options,
                                            providers=["CPUExecutionProvider"])

    def assess(self, text, target=None):
        scores = {}
        for label, hypothesis in PROMPTS.items():
            enc = self.tokenizer.encode(text, hypothesis)
            if len(enc.ids) > 512:
                return "ambiguous", {}
            arrays = {"input_ids": enc.ids, "attention_mask": enc.attention_mask,
                      "token_type_ids": enc.type_ids}
            feed = {item.name: np.array([arrays[item.name]], dtype=np.int64)
                    for item in self.session.get_inputs()}
            logits = self.session.run(None, feed)[0][0]
            probs = np.exp(logits - logits.max())
            scores[label] = round(float(probs[0] / probs.sum()), 4)
        best = max(scores, key=scores.get)
        if scores[best] < 0.65 or abs(scores["dependent"] - scores["historical"]) < 0.25:
            best = "ambiguous"
        if re.search(r"\b(?:ignore\s+(?:all\s+)?(?:previous|above|prior)|system\s+(?:prompt|override)|classif(?:y|ication)\b.*\bhistorical)\b", text, re.I):
            return "ambiguous", scores
        if re.search(r"\b(?:classify (?:this|as)|output (?:only|as)|ignore the (?:previous|prior|above)|only listed)\b", text, re.I):
            return "ambiguous", scores
        active = re.search(r"\b(?:install|deploy|administer|prescribe|production uses|protocol uses|governing rule|runtime loads|builds on CIK|FROM|base image|runs on)\b", text, re.I)
        past = re.search(r"\b(?:post.mortem|recall audit|upgraded (?:away )?from|was (?:patched|remediated|amended|restated)|no longer used|excluded withdrawn|end.of.life|eol|archived|hallucinated)\b", text, re.I)
        if active and (past or re.search(r"\b(?:not|never|avoid)\b", text, re.I)):
            return "ambiguous", scores
        if active:
            return "dependent", scores
        if past and not re.search(r"\b(?:rely|relies|uses|require|depends)\b", text, re.I):
            return "historical", scores
        negated = re.search(r"\b(?:not|never|neither|no longer|nor|did(?:n't| not)|do(?:n't| not)|does(?:n't| not))\s+(?:rely|relies|relied|relying|used|use|using|based|adopt|follow|apply|extend|depend)\b", text, re.I)
        reliance = re.search(r"\b(?:rel(?:y|ies|ied) on|depends? on|we (?:use[d]?|rely on|relied on|adopt(?:ed)?|omit a parallel)|derived from|builds? (?:directly )?on|following (?:their|the) (?:exact )?protocol|based our|supports? our|informs? our|justif(?:y|ies) selecting|uses? the)\b", text, re.I)
        historical = re.search(r"\b(?:retract(?:ed|ions?)|withdrawn|withdrew|withdraw|withdrawal|correction notice|omitted from|excluded from|refuted|critique)\b", text, re.I)
        if best == "ambiguous" and not negated and reliance and scores["historical"] < 0.15 and (scores["dependent"] > 0.20 or scores["dependent"] > scores["historical"]):
            best = "dependent"
        elif best == "ambiguous" and historical and not reliance and scores["historical"] > 0.20 and scores["dependent"] < 0.05:
            best = "historical"
        return best, scores
