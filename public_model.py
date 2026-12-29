"""Real loopback inference; the existing router handles bounded retries/cooldown."""
import os
from .hybrid_router import HybridRouter, Provider, _post, _cloud_providers

def create_router():
    def infer(system, prompt, timeout):
        data = _post("http://127.0.0.1:11435/v1/chat/completions",
                     {"model":"smollm2-135m", "messages":[{"role":"system","content":system},
                      {"role":"user","content":prompt}], "max_tokens":64, "temperature":0.2,
                      "stream":False}, {}, timeout)
        return data["choices"][0]["message"]["content"]
    providers = [Provider("local-smollm2", True, infer)]
    # Default disabled. Operator must review provider terms and explicitly enable.
    cloud_enabled = os.getenv("SMEM_PUBLIC_ALLOW_CLOUD", "false") == "true"
    if cloud_enabled:
        class Settings:
            openai_model = ""
            gemini_model = os.getenv("GEMINI_MODEL", "")
            def _get_openai_key(self): return ""
            def _get_gemini_key(self): return os.getenv("GEMINI_API_KEY", "")
        providers.extend(_cloud_providers(Settings()))
    return HybridRouter(providers, cloud_enabled=cloud_enabled)
