"""Local AI inference and deterministic basic arithmetic."""
import os
import re
from decimal import Decimal, localcontext
from .hybrid_router import HybridRouter, Provider, ProviderFailed, _post, _cloud_providers
from .local_model_runtime import LITE, BALANCED

_NUMBER = r"[+-]?(?:[0-9]{1,12}(?:\.[0-9]{1,12})?|\.[0-9]{1,12})"

# Match complete, simple requests only; do not extract arithmetic from unrelated text.
_OPERATOR = r"[+\-*/×÷]|plus|minus|times|multiplied\s+by|divided\s+by|x"
_MATH = re.compile(
    rf"\s*(?:please\s+)?(?:use\s+smart\s+brain(?:\s+2\.1\s+secure)?\s+to\s+)?"
    rf"(?:(?:calculate|compute|solve|what\s+is|what's)\s+)?"
    rf"({_NUMBER})\s*({_OPERATOR})\s*({_NUMBER})\s*[?=.]?"
    rf"(?:\s+keep\s+cloud\s+ai\s+disabled\s+and\s+show\s+the\s+result\s+and\s+engine\s+name[.!]?)?\s*",
    re.IGNORECASE,
)
_WORD_OPS = {
    "plus": "+", "minus": "-", "times": "*", "multiplied by": "*",
    "divided by": "/", "x": "*",
}

class SmartRouter(HybridRouter):

    def route(self, query, local_context, *,
              privacy="private",
              allow_cloud=False,
              principal_cloud=False):

        if (
            isinstance(query, str)
            and len(query) <= 128
            and privacy in ("private", "public")
            and isinstance(allow_cloud, bool)
        ):
            match = _MATH.fullmatch(query)

            if match:
                a, op, b = match.groups()
                op = " ".join(op.lower().split())
                op = _WORD_OPS.get(op, op)

                with localcontext() as ctx:
                    ctx.prec = 64
                    x, y = Decimal(a), Decimal(b)

                    if op in ("/", "÷") and y == 0:
                        reply = "Division by zero is undefined."
                    else:
                        if op == "+":
                            result = x + y
                        elif op == "-":
                            result = x - y
                        elif op in ("*", "×"):
                            result = x * y
                        else:
                            ctx.prec = 28
                            result = x / y

                        reply = str(result)

                        if "E" in reply:
                            reply = format(result, "f")

                        if "." in reply:
                            reply = reply.rstrip("0").rstrip(".")

                return {
                    "reply": reply,
                    "provider": "local-calculator",
                    "route": ["local-calculator:ok"],
                    "attempts": 1,
                }

        return super().route(
            query,
            local_context,
            privacy=privacy,
            allow_cloud=allow_cloud,
            principal_cloud=principal_cloud,
        )


def create_router(profile=LITE):
    providers = []
    if profile is not None:
        if profile not in (LITE, BALANCED):
            raise ValueError("Unknown local model profile")
        def infer(system, prompt, timeout):
            # Keep the factual memory context and privacy instructions unchanged.
            system += ("\nAnswer directly and concisely. Do not invent facts. "
                       "If information is insufficient, say so.")
            data = _post(
                "http://127.0.0.1:11435/v1/chat/completions",
                {"model": profile.alias,
                 "messages": [{"role": "system", "content": system},
                              {"role": "user", "content": prompt}],
                 "max_tokens": profile.max_tokens, "temperature": 0.1,
                 "stream": False},
                {}, timeout,
            )
            choice = data["choices"][0]
            reply = choice["message"]["content"]
            if not isinstance(reply, str) or not reply.strip():
                raise ProviderFailed(True)
            if choice.get("finish_reason") == "length":
                reply += "\n[Local model reached its response length limit.]"
            return reply
        # This name identifies the actual selected model, never a larger substitute.
        providers.append(Provider("local-" + profile.alias, True, infer))

    cloud_enabled = os.getenv("SMEM_PUBLIC_ALLOW_CLOUD", "false") == "true"
    if cloud_enabled:
        class Settings:
            openai_model = ""
            gemini_model = os.getenv("GEMINI_MODEL", "")
            def _get_openai_key(self): return ""
            def _get_gemini_key(self): return os.getenv("GEMINI_API_KEY", "")
        providers.extend(_cloud_providers(Settings()))
    return SmartRouter(providers, cloud_enabled=cloud_enabled,
                       route_timeout=45, attempt_timeout=22)
