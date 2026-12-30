"""Local AI inference and deterministic basic arithmetic."""
import os
import re
from decimal import Decimal, localcontext
from .hybrid_router import HybridRouter, Provider, _post, _cloud_providers

_NUMBER = r"[+-]?(?:[0-9]{1,12}(?:\.[0-9]{1,12})?|\.[0-9]{1,12})"

_MATH = re.compile(
    rf"\s*(?:(?:calculate|compute|solve|what\s+is|what's)\s+)?"
    rf"({_NUMBER})\s*([+\-*/×÷])\s*({_NUMBER})\s*[?=]?\s*",
    re.IGNORECASE,
)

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


def create_router():

    def infer(system, prompt, timeout):
        data = _post(
            "http://127.0.0.1:11435/v1/chat/completions",
            {
                "model": "smollm2-135m",
                "messages": [
                    {"role": "system", "content": system},
                    {"role": "user", "content": prompt},
                ],
                "max_tokens": 64,
                "temperature": 0.2,
                "stream": False,
            },
            {},
            timeout,
        )

        return data["choices"][0]["message"]["content"]

    providers = [
        Provider("local-smollm2", True, infer)
    ]

    cloud_enabled = (
        os.getenv("SMEM_PUBLIC_ALLOW_CLOUD", "false") == "true"
    )

    if cloud_enabled:

        class Settings:
            openai_model = ""
            gemini_model = os.getenv("GEMINI_MODEL", "")

            def _get_openai_key(self):
                return ""

            def _get_gemini_key(self):
                return os.getenv("GEMINI_API_KEY", "")

        providers.extend(_cloud_providers(Settings()))

    return SmartRouter(
        providers,
        cloud_enabled=cloud_enabled,
    )
