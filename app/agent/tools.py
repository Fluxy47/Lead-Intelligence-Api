"""The only things the agent can do: search, look up earlier enquiries, and hand in a draft."""

import json
import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any, Protocol

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.knowledge.search import Passage

NAME_PLACEHOLDER = "{{name}}"
CASE_STUDIES = "case-studies.md"


def _tool(name: str, description: str, properties: dict[str, Any]) -> dict[str, Any]:
    """Describe a tool in the format the LLM expects."""
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {
                "type": "object",
                "properties": properties,
                "required": list(properties),
                "additionalProperties": False,
            },
        },
    }


SEARCH = _tool(
    "search_documents",
    "Search the company documents for services, prices, process, support, security and contracts. "
    "Returns numbered passages. Search once for each topic.",
    {"query": {"type": "string", "description": "What you want to know, as a short question"}},
)
PREVIOUS = _tool(
    "previous_enquiries",
    "Check whether this person has contacted the company before.",
    {},
)
SUBMIT = _tool(
    "submit_draft",
    "Hand in the finished email for human review. This ends your work.",
    {
        "subject": {"type": "string"},
        "body": {"type": "string", "description": f"Starts with 'Hi {NAME_PLACEHOLDER},'"},
        "source_numbers": {
            "type": "array",
            "items": {"type": "integer"},
            "description": "Numbers of the passages that support the facts in the email",
        },
    },
)


_SOURCE_NOTE = re.compile(r"[\[【]\s*\d+|\bsources?\s*#?\d", re.IGNORECASE)


class Workspace(Protocol):
    """What the agent may read. Implemented by the service, and by a fake in tests."""

    def search(self, query: str) -> list[Passage]: ...

    def previous_enquiries(self) -> str: ...


class _SearchArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: str = Field(min_length=3, max_length=300)


class Draft(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    subject: str = Field(min_length=5, max_length=120)
    body: str = Field(min_length=80, max_length=2500)
    source_numbers: list[int] = Field(min_length=1)


@dataclass
class Toolbox:
    """Runs tool calls and remembers every passage the agent has seen."""

    workspace: Workspace
    passages: list[Passage] = field(default_factory=list)
    draft: Draft | None = None

    def run(self, name: str, arguments: str) -> str:
        """Run one tool and return text for the LLM. Mistakes come back as text, so it can fix them."""
        try:
            values = json.loads(arguments or "{}")
            if name == "search_documents":
                return self._search(_SearchArguments.model_validate(values).query)
            if name == "previous_enquiries":
                return self.workspace.previous_enquiries()
            if name == "submit_draft":
                return self._submit(Draft.model_validate(values))
        except json.JSONDecodeError:
            return "Error: the arguments are not valid JSON."
        except ValidationError as exc:
            problems = "; ".join(
                f"{'.'.join(map(str, error['loc']))}: {error['msg']}" for error in exc.errors()
            )
            return f"Error: {problems}"
        return f"Error: there is no tool named {name}."

    def _search(self, query: str) -> str:
        """Number the passages. A passage keeps its number when it is found again."""
        lines = []
        for passage in self.workspace.search(query):
            known = [(p.path, p.heading, p.content) for p in self.passages]
            key = (passage.path, passage.heading, passage.content)
            if key not in known:
                self.passages.append(passage)
                known.append(key)
            number = known.index(key) + 1
            lines.append(f"[{number}] {passage.title} > {passage.heading}\n{passage.content}")
        return "\n\n".join(lines) or "Nothing found."

    def _submit(self, draft: Draft) -> str:
        """Accept the draft, or say what has to change."""
        problems = []
        if not draft.body.startswith(f"Hi {NAME_PLACEHOLDER},"):
            problems.append(f"the body must start with 'Hi {NAME_PLACEHOLDER},'")
        if _SOURCE_NOTE.search(f"{draft.subject} {draft.body}"):
            problems.append("remove source notes like [1] or (source 1). The customer must not see them")
        unknown = [n for n in draft.source_numbers if not 1 <= n <= len(self.passages)]
        if unknown:
            problems.append(f"these source numbers don't exist: {unknown}")
        if problems:
            return "Error: " + "; ".join(problems)
        self.draft = draft
        return "Draft handed in for human review."


_AMOUNT = re.compile(r"(?:[$€£]\s?\d[\d,]*(?:\.\d+)?|\d+(?:\.\d+)?\s?%)")
_DURATION = re.compile(
    r"\d+(?:\s?(?:to|-)\s?\d+)?[\s-]?(?:hour|(?:business |working )?day|week|month)s?\b", re.IGNORECASE
)
_CONTACT = re.compile(r"(?:https?://\S+|\b[\w.+-]+@[\w-]+\.[\w.-]+)")


def find_warnings(draft: Draft, sources: list[Passage], message: str) -> list[str]:
    """List prices, percentages, deadlines and links that a reviewer must check by hand."""
    source_text = " ".join(passage.content for passage in sources)

    def plain(value: str) -> str:
        """Remove spaces so that 10 % equals 10%."""
        return re.sub(r"\s", "", value).rstrip(".,")

    known = {plain(value) for value in _AMOUNT.findall(source_text)}
    from_lead = {plain(value) for value in _AMOUNT.findall(message)}
    warnings = []
    for amount in dict.fromkeys(plain(v) for v in _AMOUNT.findall(f"{draft.subject} {draft.body}")):
        if amount not in known:
            origin = "only the lead mentioned it" if amount in from_lead else "it may be a calculation"
            warnings.append(f"{amount} isn't in the cited documents ({origin})")

    def durations(value: str) -> list[str]:
        """Find times such as '3 to 5 weeks', written in one consistent way."""
        value = re.sub(r"[\u2010-\u2015]", "-", unicodedata.normalize("NFKC", value)).lower()
        found = (re.sub(r"\s?(?:to|-)\s?(?=\d)", " to ", item) for item in _DURATION.findall(value))
        return [re.sub(r"[\s-]+", " ", item).rstrip("s") + "s" for item in found]

    def times_in(passages: list[Passage]) -> set[str]:
        """Collect every time mentioned in these passages."""
        return {item for passage in passages for item in durations(passage.content)}

    rules = times_in([p for p in sources if p.path != CASE_STUDIES])
    examples = times_in([p for p in sources if p.path == CASE_STUDIES])
    for item in dict.fromkeys(durations(draft.body)):
        if item not in rules:
            origin = "from a case study, so it isn't a promise" if item in examples else "not in the cited documents"
            warnings.append(f"'{item}' is {origin}")
    for contact in dict.fromkeys(plain(v) for v in _CONTACT.findall(draft.body)):
        if contact not in source_text:
            warnings.append(f"{contact} isn't in the cited documents")
    return warnings
