import re
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, PositiveInt, model_validator


ReviewStatus = Literal["draft", "pending", "approved"]


def success(data):
    return {"success": True, "data": data, "error": None}


class QuestionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    content: str = Field(pattern=r"\S")
    type: Literal["single", "multiple", "blank"]
    options: list[str]
    answer: str = Field(pattern=r"\S")
    analysis: str = ""
    primary_point_id: PositiveInt | None = None
    knowledge_point_ids: list[PositiveInt] = Field(default_factory=list)
    difficulty: int = Field(ge=1, le=3)

    @model_validator(mode="after")
    def validate_answer(self) -> Self:
        if self.primary_point_id is not None and self.primary_point_id not in self.knowledge_point_ids:
            raise ValueError("主知识点必须在所选知识点中")
        if self.type == "blank":
            if self.options:
                raise ValueError("填空题不能有选项")
            return self

        if not 2 <= len(self.options) <= 26 or any(not s.strip() for s in self.options):
            raise ValueError("选择题需要 2 到 26 个非空选项")

        answer = self.answer.strip()
        if not re.fullmatch(r"[A-Za-z](?:\s*(?:[,，]\s*)?[A-Za-z])*", answer):
            raise ValueError("选择题答案请填写选项字母")
        letters = re.findall(r"[A-Z]", answer.upper())
        if any(ord(letter) - ord("A") >= len(self.options) for letter in letters):
            raise ValueError("答案超出选项范围")
        if self.type == "single" and len(letters) != 1:
            raise ValueError("单选题只能有一个答案")
        if self.type == "multiple" and (len(letters) < 2 or len(set(letters)) != len(letters)):
            raise ValueError("多选题需要至少两个不同的字母，且不能重复")
        self.answer = "".join(sorted(letters))
        return self


class Login(BaseModel):
    model_config = ConfigDict(extra="forbid")

    username: str
    password: str


class QuestionReview(BaseModel):
    model_config = ConfigDict(extra="forbid")

    review_status: ReviewStatus
