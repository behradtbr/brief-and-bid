# Verified local model configuration

Generation model: **Qwen/Qwen3.6-27B**, cached revision `8f33b98937c6031bb49e713dee3e8e185aafd26f`. All 15 safetensors shards exist. The disk checkpoint is not prequantized; the inspected running server loads it with BitsAndBytes `load_in_4bit=True`, NF4, double quantization, bfloat16 compute and SDPA. Its reported engine is `transformers-nf4-local`. This is not vLLM.

Hardware: RTX 5090, 32607 MiB VRAM, driver 580.126.09, CUDA 13.0. Shared generation occupies approximately 18.8 GiB device memory. Model service environment: Python 3.11, PyTorch 2.12.1+cu130, Transformers 5.20.2, BitsAndBytes 0.49.2. Context limit 8192 including output; single-request lock; generation stopping limit 300 seconds. Application default wall-clock timeout 180 seconds. App permits 12,000 job characters; tokenization may still reject unusual inputs that exceed context, so shorten them on 413/truncation errors.

Actual identity, config, quantization inspection and hardware are recorded in `evidence/model-environment.json`. API reports model IDs, and stream packets are checked when they include identity. No Qwen 3.5 substitution was made; the user explicitly requires 3.6.

The existing service at `http://127.0.0.1:8120/v1` is shared infrastructure. We did not stop or reconfigure it. Its SSE interface was exercised by actual analysis/generation, cancellation and benchmarks. `scripts/serve_qwen.py` preserves the inspected compatible fallback server implementation for independent setup; a second copy was not launched because it would compete for the same GPU memory.

To launch independently after ensuring the GPU has capacity and no conflicting service:

```bash
# Use a CUDA environment with the exact verified libraries listed above, plus accelerate/fastapi/uvicorn.
export MODEL_PATH=/absolute/path/to/cached/Qwen/snapshot
export MODEL_PORT=8120
python scripts/serve_qwen.py
```

The fallback reads existing artifacts with `local_files_only=True`; it does not download weights. Its loopback interface is intended for trusted local applications and has no independent authentication. Do not expose it publicly. Model endpoint and optional bearer token are configurable in the app; private client content must not be sent to external providers.

## vLLM exception

vLLM is absent in the inspected default, app and shared serving environments. The shared GPU is already occupied; an independent Qwen 27B NF4 server would exceed available capacity. We preserved the working designated-model service. No vLLM deployment, continuous batching, PagedAttention, prefix cache or chunked prefill result is claimed.

Official [quantization documentation](https://docs.vllm.ai/en/latest/features/quantization/) lists supported formats, but support in general is not proof of this model/hardware/version combination. Before production: select and install a compatible vLLM version in a separate environment; verify Qwen architecture and RTX 5090 kernel support; use the actual HF checkpoint with supported BitsAndBytes loading (not an Ollama tag); schedule GPU capacity; start with a bounded context/concurrency; run the same evaluation and performance harness. Do not replace NF4 with GGUF/AWQ/GPTQ silently. This remains unverified.

## Judge

`rag-deepeval-gemma3:4b-q4` is an Ollama tag, actual format GGUF Q4_K_M, 3.9B parameters, digest `3eb76c18cfa1ac221ea17af85f014f069d382259daba79c6f67d698f5f85c3e1`. Its API is at loopback port 11434. It is not an NF4/vLLM artifact. The custom `DeepEvalBaseLLM` adapter and `BaseMetric` rubric in `evals/judge.py` were run with DeepEval 4.3.2, structured JSON schemas and bounded retries. Adapter follows the [official custom model interface](https://deepeval.com/guides/guides-using-custom-llms). Gemma is used only for evaluation. Outputs include explanations and timing counters. Its blind spots are documented in evaluation results.
