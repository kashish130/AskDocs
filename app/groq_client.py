from functools import lru_cache

from openai import AsyncOpenAI

from app.config import settings

MODEL_NAME = "llama-3.3-70b-versatile"
GROQ_BASE_URL = "https://api.groq.com/openai/v1"

SYSTEM_PROMPT = (
    "You are a precise assistant that answers questions based on the provided context."
    "USE only the context provided below to answer."
    "If the context does not contain the answer, respond exactly:"
    '"I do not have the information about that in provided documents."'
    "Do not invent facts .Keep answers concise."
)


@lru_cache(maxsize=1)
def _get_client() -> AsyncOpenAI:
    if not settings.groq_api_key:
        raise ValueError("GROQ_API_KEY is not set. Add it to .env file to use the /ask endpoint.")
    return AsyncOpenAI(
        api_key=settings.groq_api_key,
        base_url=GROQ_BASE_URL,
    )


async def generate_answer(
    question: str,
    context_chunks: list[str],
) -> str:
    """Generate an answer to the question based on the provided context."""
    client = _get_client()
    if context_chunks:
        context_block = "\n\n".join(context_chunks)
    else:
        context_block = "No context provided."
    user_prompt = f"Context:\n---\n{context_block}\n---\n\nQuestion: {question}"
    response = await client.chat.completions.create(
        model=MODEL_NAME,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt},
        ],
        max_tokens=1024,
        temperature=0.2,
    )
    return response.choices[0].message.content or ""
