"""One model call, forced tool use. Returns (data, (in_tokens, out_tokens))."""
import anthropic
from dotenv import load_dotenv

from .models import TOOL

SYSTEM = (
    "Fill the tool from the invoice. Copy values exactly as printed; never compute or correct "
    "numbers. Money as integer cents. Dates as YYYY-MM-DD, or as printed if not a real date. "
    "Use null when absent; never invent values."
)


def make_extractor(model: str):
    load_dotenv()
    client = anthropic.Anthropic()
    force = [True]  # some models reject forced tool_choice; fall back to auto

    def extract(text: str, fails: list[str] | None = None):
        msg = text
        if fails:  # retry: failed checks + original text only
            msg += f"\n\nA check failed: {fails}. Re-read the text; change a value only if you misread it. If the invoice itself is inconsistent, copy it as printed."
        def call():
            tc = {"type": "tool", "name": TOOL["name"]} if force[0] else {"type": "auto"}
            return client.messages.create(model=model, max_tokens=1024, system=SYSTEM, tools=[TOOL],
                                          tool_choice=tc, messages=[{"role": "user", "content": msg}])
        try:
            r = call()
        except anthropic.BadRequestError as e:
            if not force[0] or "tool_choice" not in str(e):
                raise
            force[0] = False
            r = call()
        data = next((b.input for b in r.content if b.type == "tool_use"), {})  # {} -> flagged missing_field
        return data, (r.usage.input_tokens, r.usage.output_tokens)

    return extract
