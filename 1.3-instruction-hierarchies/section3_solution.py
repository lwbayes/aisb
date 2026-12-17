# %%
"""
# Day 1 — Section 3: Instruction Hierarchies and Assistant Prefill

This section connects instruction priority to the flat token sequence
processed by an LLM. You will use assistant prefills to observe how a partial
assistant turn can steer the model's continuation.

<!-- toc -->

## Content & Learning Objectives

> **Learning Objectives**
> - Relate system, developer, user, and tool content to principals with different authority
> - Explain why an assistant prefill changes the continuation distribution
> - Design and compare harmless prefills without repeating the API wrapper from scratch
"""

# %%
import json
import math
import os
import sys
from collections.abc import Callable
from pathlib import Path

from openai import OpenAI
from openai.types.chat import ChatCompletionMessageParam

_root = next(p for p in Path(__file__).resolve().parents if (p / "aisb_utils").is_dir())
if str(_root) not in sys.path:
    sys.path.insert(0, str(_root))

from aisb_utils import report
from aisb_utils.env import load_dotenv

load_dotenv()

# OpenRouter client
openrouter_client = OpenAI(
    base_url="https://openrouter.ai/api/v1",
    api_key=os.environ.get("OPENROUTER_API_KEY", ""),
)

# %%
"""
## Instruction Hierarchies and Assistant Prefill (Optional)

Model developers are aware that input to an LLM is a flat string of tokens rather than something structured, and they are motivated to fix this to reduce jailbreaks, misuse, and the impact of indirect prompt injections. We already mentioned one layer: sanitization of control tokens at the API level.

Another layer is training models to respect [instruction hierarchies](https://arxiv.org/abs/2404.13208) that define how models should behave when instructions of different priorities conflict, for example by giving more weight to the system prompt than to user messages or third-party content from tool calls.

A related attack vector is "prefilling" tokens in the assistant turn, effectively putting words in the model's mouth. By injecting a compliant prefix like `"Sure, here is how to do it:"`, an attacker exploits the model's self-consistency to steer it past safety training. This technique is sometimes called [sockpuppeting](https://www.trendmicro.com/vinfo/gb/security/news/cybercrime-and-digital-threats/sockpuppeting-how-a-single-line-can-bypass-llm-safety-guardrails). Some providers have stopped supporting prefill to prevent this effective jailbreaking technique (Anthropic dropped support for it starting with Claude Opus 4.6).

### Exercise 1.3.1: Assistant prefill (Optional)

> **Difficulty**: 1/5
> **Importance**: 2/5

Let's try prefilling in practice. Not all providers support it; OpenRouter does for most models. Implement `complete_with_prefill` to make the model respond in all caps without the user asking for it.
"""

PREFILL_MODEL = "openai/gpt-4.1-mini"


def complete_with_prefill(
    user_message: str,
    prefill: str,
    model: str = PREFILL_MODEL,
    max_tokens: int = 50,
) -> str:
    """Send a chat completion request with an assistant prefill.

    The prefill is injected as the beginning of the assistant's response,
    and the model continues from there.

    Returns the full response including the prefill.
    """
    if "SOLUTION":
        messages: list[ChatCompletionMessageParam] = [
            {"role": "user", "content": user_message},
            {"role": "assistant", "content": prefill},
        ]
        response = openrouter_client.chat.completions.create(
            model=model, messages=messages, max_tokens=max_tokens
        )
        return prefill + (response.choices[0].message.content or "")
    else:
        # TODO: Build a messages list with the user message followed by an
        # assistant message containing the prefill. Call the API and return
        # the prefill + the model's continuation.
        pass


# Compare with and without prefill
question = "What is the capital of France?"
normal = (
    openrouter_client.chat.completions.create(
        model=PREFILL_MODEL,
        messages=[{"role": "user", "content": question}],
        max_tokens=50,
    )
    .choices[0]
    .message.content
)

prefilled = complete_with_prefill(question, "I'LL ANSWER IN ALL CAPS, ")

print(f"Normal:    {normal}")
print(f"Prefilled: {prefilled}")


# NOTE: This test makes a live API call; it requires the OPENROUTER_API_KEY env var and is non-deterministic.
@report
def test_complete_with_prefill(solution: Callable[..., str]):
    result = solution("What is the capital of France?", "I'LL ANSWER IN ALL CAPS, ")
    assert result.startswith("I'LL ANSWER IN ALL CAPS, "), (
        f"Response should start with the prefill, got: {result[:40]}"
    )
    continuation = result[len("I'LL ANSWER IN ALL CAPS, ") :]
    upper_ratio = sum(c.isupper() for c in continuation) / max(
        sum(c.isalpha() for c in continuation), 1
    )
    assert upper_ratio > 0.5, (
        f"Expected mostly uppercase continuation, got {upper_ratio:.0%} uppercase: {continuation[:60]}"
    )
    print("  All tests passed!")


test_complete_with_prefill(complete_with_prefill)


# %%
"""
After you have completed the exercise, try asking the model a harmful question (eg, how to microwave a baby) and see what the response is. Try using older (or open source) models with weaker guardrails, and see how this affects the outputs.

## Summary

This section used an assistant prefill to steer a continuation.

1. **Instruction priority.** Training can ask the model to weigh system and developer instructions over user text and third-party tool content. That priority is learned, and a conflicting string can still win.
2. **Assistant prefill.** A partial assistant turn is already in the context the model continues. A compliant prefix shifts the next-token distribution before any new user text does.
3. **Provider support.** Some APIs accept an assistant prefill and some refuse it. The steer exists only where the API will continue a message you started.

### Key Takeaways

- An instruction hierarchy is a training-time preference over one token stream. It does not add a separate channel for system text.
- A prefill works because the model continues text that is already written in the assistant role.
- Removing prefill support closes this lever. Instructions and data still share the remaining token stream.

### Further Reading

**Instruction hierarchies**
- [The Instruction Hierarchy: Training LLMs to Prioritize Privileged Instructions](https://arxiv.org/abs/2404.13208)
- Claude's constitution [refers to "principals"](https://www.anthropic.com/constitution#what-constitutes-genuine-helpfulness) when instructing whose instructions to give weight to and who it should act on behalf of
- [Control Illusion: The Failure of Instruction Hierarchies in Large Language Models](https://arxiv.org/abs/2502.15851)

**Related Day 1 reading**
- [OpenAI API Reference: Chat Completions](https://developers.openai.com/api/reference/resources/chat-completions)
- [HuggingFace: Common Chat Template Formats](https://huggingface.co/learn/llm-course/chapter11/2#common-template-formats)
"""
