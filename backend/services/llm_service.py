import os
from dotenv import load_dotenv
from typing import Type, TypeVar, List, Dict, Any
from pydantic import BaseModel
from openai import OpenAI

load_dotenv()

client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
EMBEDDINGS_MODEL = os.getenv("OPENAI_EMBEDDINGS_MODEL", "text-embedding-3-large")

T = TypeVar("T", bound=BaseModel)


class LLMService:
    """
    שכבת תקשורת עם LLM.

    אחראית על:
    - קריאות ל-OpenAI
    - תמיכה ב-messages (system/user)
    - structured output עם Pydantic
    """

    def __init__(self, model_name: str = OPENAI_MODEL):
        self.model_name = model_name

    # ------------------------------------------------------------
    # Structured output (הפונקציה המרכזית שלך)
    # ------------------------------------------------------------

    def generate_structured(
        self,
        messages: List[Dict[str, str]],
        response_model: Type[T],
        temperature: float = 0.2
    ) -> T:
        """
        קריאה ל-LLM שמחזירה אובייקט מובנה (Pydantic).
        """

        response = client.responses.parse(
            model=self.model_name,
            input=messages,
            text_format=response_model
        )

        # OpenAI כבר מחזיר structured output מוכן
        # אין צורך ב-generate_text בכלל

        try:
            return response_model.model_validate(response.output_parsed)
        except Exception as e:
            raise ValueError(
                f"Failed to parse structured output into {response_model.__name__}: {e}"
            )

    # ------------------------------------------------------------
    # Optional: future free-text mode
    # ------------------------------------------------------------

    def generate_text(
        self,
        messages: List[Dict[str, str]],
        temperature: float = 0.2
    ) -> str:
        """
        אופציונלי - טקסט חופשי (לא חובה ל-Agent הזה).
        """

        response = client.responses.create(
            model=self.model_name,
            input=messages,
            temperature=temperature
        )

        return response.output_text

    def embed_texts(
        self,
        texts: list[str],
        model_name: str | None = None,
    ) -> list[list[float]]:
        """Embed a list of texts using the OpenAI embeddings API."""

        model = model_name or EMBEDDINGS_MODEL
        response = client.embeddings.create(
            model=model,
            input=texts,
        )

        return [item.embedding for item in response.data]