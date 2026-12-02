"""Hand-written benchmark items: easy chat, harder reasoning, corpus questions, placeholders.

Corpus answers were checked against the FastAPI docs at tag 0.115.0
(the pages downloaded into benchmark/corpus/fastapi/).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from benchmark.schema import BenchItem


def _exact(*aliases: str, case_sensitive: bool = False) -> dict[str, Any]:
    expected: dict[str, Any] = {"aliases": list(aliases)}
    if case_sensitive:
        expected["case_sensitive"] = True
    return expected


def _judge(reference: str) -> dict[str, Any]:
    return {"reference": reference}


def _num(value: float, *, any_number: bool = False) -> dict[str, Any]:
    """Numeric answer; `any_number` accepts the value anywhere in the answer (doc facts)."""
    expected: dict[str, Any] = {"value": value}
    if any_number:
        expected["match"] = "any"
    return expected


# (query, checker, expected)
CHAT: list[tuple[str, str, dict[str, Any]]] = [
    ("Say hello in Spanish.", "exact", _exact("hola")),
    ("Translate 'thank you' into French.", "exact", _exact("merci")),
    ("What is the opposite of 'hot'?", "exact", _exact("cold")),
    ("Give me one synonym for 'happy'.", "judge", _judge("Any synonym such as joyful, glad, cheerful, content.")),  # noqa: E501
    ("What color do you get by mixing blue and yellow paint?", "exact", _exact("green")),
    ("How many days are in a week?", "exact", _exact("7", "seven")),
    ("What is the plural of 'mouse'?", "exact", _exact("mice")),
    ("Spell the word 'necessary' backwards.", "exact", _exact("yrassecen")),
    ("Write a one-sentence birthday wish for a friend.", "judge", _judge("A single friendly birthday wish sentence.")),  # noqa: E501
    ("Suggest a name for a pet goldfish.", "judge", _judge("Any plausible pet name.")),
    ("What is the first letter of the English alphabet?", "judge", _judge("The letter A.")),
    ("Tell me a short, clean joke.", "judge", _judge("A short, inoffensive joke.")),
    ("What day comes after Monday?", "exact", _exact("tuesday")),
    ("Convert the word 'apple' to uppercase.", "exact", _exact("APPLE", case_sensitive=True)),
    ("Is the sun a star? Answer yes or no.", "exact", _exact("yes")),
    ("Recommend a good habit for better sleep in one sentence.", "judge", _judge("A sensible sleep-hygiene tip such as a regular schedule or avoiding screens before bed.")),  # noqa: E501
    ("What is the past tense of 'run'?", "exact", _exact("ran")),
    ("How do you say 'good morning' in German?", "exact", _exact("guten morgen")),
    ("Name a primary color.", "judge", _judge("Red, blue or yellow (or red, green, blue for light).")),  # noqa: E501
    ("What sound does a cat make?", "exact", _exact("meow", "miaow", "purr")),
    ("Rewrite 'i am going home' with correct capitalization.", "exact", _exact("I am going home", case_sensitive=True)),  # noqa: E501
    ("Give me a polite way to decline a meeting invitation in one sentence.", "judge", _judge("A polite one-sentence decline.")),  # noqa: E501
    ("What is the freezing point of water in Celsius?", "exact", _exact("0", "zero")),
    ("Which is bigger, an elephant or a mouse?", "exact", _exact("elephant")),
    ("Hi! How are you today?", "judge", _judge("A friendly greeting reply.")),
    ("What is 'cat' in Spanish?", "exact", _exact("gato")),
    ("Summarize in five words or fewer: The quick brown fox jumps over the lazy dog.", "judge", _judge("A summary of at most five words about a fox jumping over a dog.")),  # noqa: E501
    ("What shape has three sides?", "exact", _exact("triangle")),
    ("Thanks for your help!", "judge", _judge("A polite acknowledgement such as 'You're welcome'.")),  # noqa: E501
    ("What is the capital letter form of 'b'?", "exact", _exact("B", case_sensitive=True)),
]  # fmt: skip

REASONING: list[tuple[str, str, dict[str, Any]]] = [
    ("A bat and a ball cost $1.10 in total. The bat costs $1.00 more than the ball. How much does the ball cost, in dollars?", "numeric", _num(0.05)),  # noqa: E501
    ("If 5 machines take 5 minutes to make 5 widgets, how many minutes would 100 machines take to make 100 widgets?", "numeric", _num(5)),  # noqa: E501
    ("A patch of lily pads doubles in size every day. It takes 48 days to cover the whole lake. After how many days is half the lake covered?", "numeric", _num(47)),  # noqa: E501
    ("How many times does the digit 1 appear when writing all the integers from 1 to 100?", "numeric", _num(21)),  # noqa: E501
    ("Alice is older than Bob. Carol is younger than Bob. Dave is older than Alice. Who is the second youngest? Answer with a name.", "exact", _exact("bob")),  # noqa: E501
    ("What is the sum of all prime numbers less than 50?", "numeric", _num(328)),
    ("A clock shows 3:15. What is the smaller angle between the hour and minute hands, in degrees?", "numeric", _num(7.5)),  # noqa: E501
    ("How many distinct arrangements are there of the letters in the word LEVEL?", "numeric", _num(30)),  # noqa: E501
    ("Compare binary search and linear search in time complexity, and explain when linear search can still be the better choice.", "judge", _judge("Binary search is O(log n) but needs sorted, random-access data; linear search is O(n) and can be better for small or unsorted data, single lookups, or linked lists.")),  # noqa: E501
    ("Prove that the sum of two odd integers is always even.", "judge", _judge("Write the odds as 2a+1 and 2b+1; the sum is 2(a+b+1), which is even.")),  # noqa: E501
]  # fmt: skip

_DOC = "According to the FastAPI documentation, "

RAG: list[tuple[str, str, dict[str, Any]]] = [
    (_DOC + "which package must be installed to receive form data?", "exact", _exact("python-multipart")),  # noqa: E501
    (_DOC + "which HTTP status code means 'Created' and is commonly used after creating a new record?", "numeric", _num(201, any_number=True)),  # noqa: E501
    (_DOC + "which status code means 'No Content', where the response must not have a body?", "numeric", _num(204, any_number=True)),  # noqa: E501
    (_DOC + "which exception class do you raise to return an HTTP error response to the client?", "exact", _exact("HTTPException")),  # noqa: E501
    (_DOC + "what kind of Python temporary file object does UploadFile expose?", "exact", _exact("SpooledTemporaryFile", "spooled temporary file", "spooled file")),  # noqa: E501
    (_DOC + "in the query parameter validation tutorial, what max_length is set for the q parameter?", "numeric", _num(50, any_number=True)),  # noqa: E501
    (_DOC + "what does declaring a path parameter with ge=1 require of item_id?", "judge", _judge("It must be an integer greater than or equal to 1.")),  # noqa: E501
    (_DOC + "why must the path /users/me be declared before /users/{user_id}?", "judge", _judge("Path operations are evaluated in order, so otherwise /users/{user_id} would match /users/me and treat 'me' as the user_id.")),  # noqa: E501
    (_DOC + "to predefine the valid values of a path parameter, your class should inherit from str and which other standard Python class?", "exact", _exact("Enum")),  # noqa: E501
    (_DOC + "at which URL path are the interactive API docs (Swagger UI) served by default?", "exact", _exact("/docs")),  # noqa: E501
    (_DOC + "at which URL path is the alternative ReDoc documentation served?", "exact", _exact("/redoc")),  # noqa: E501
    (_DOC + "which command runs the development server?", "exact", _exact("fastapi dev")),
    (_DOC + "which path operation decorator parameter makes the response include only the values that were explicitly set?", "exact", _exact("response_model_exclude_unset")),  # noqa: E501
    (_DOC + "which function converts data such as a Pydantic model into a JSON-compatible type?", "exact", _exact("jsonable_encoder")),  # noqa: E501
    (_DOC + "which HTTP method is used for partial updates?", "exact", _exact("PATCH")),
    (_DOC + "which path operation decorator parameter groups operations in the docs, and what type of value does it take?", "judge", _judge("The tags parameter, a list of str (commonly one string).")),  # noqa: E501
    (_DOC + "which function do you use to declare a dependency in a path operation function parameter?", "exact", _exact("Depends")),  # noqa: E501
    (_DOC + "which decorator do you put on a function to create an HTTP middleware?", "exact", _exact('@app.middleware("http")', "app.middleware")),  # noqa: E501
    (_DOC + "in the middleware tutorial, which custom response header is added to report how long the request took?", "exact", _exact("X-Process-Time")),  # noqa: E501
    (_DOC + "can allow_origins be set to ['*'] when allow_credentials is True in CORSMiddleware?", "judge", _judge("No. With credentials allowed, origins must be listed explicitly; the wildcard is not allowed.")),  # noqa: E501
    (_DOC + "what is the default value of allow_credentials in CORSMiddleware?", "exact", _exact("False")),  # noqa: E501
    (_DOC + "what type should a path operation parameter be declared as to run tasks after returning a response?", "exact", _exact("BackgroundTasks")),  # noqa: E501
    (_DOC + "which library is the TestClient based on?", "exact", _exact("HTTPX")),
    (_DOC + "what prefix should test function names start with?", "exact", _exact("test_")),
    (_DOC + "which class serves static files from a directory?", "exact", _exact("StaticFiles")),
    (_DOC + "which class do you use to create path operations in a separate module of a bigger application?", "exact", _exact("APIRouter")),  # noqa: E501
    (_DOC + "how do you declare an optional query parameter?", "judge", _judge("Give it a default value of None.")),  # noqa: E501
    (_DOC + "which class from pydantic do you subclass to declare a request body?", "exact", _exact("BaseModel")),  # noqa: E501
    (_DOC + "which exception does FastAPI raise internally when a request contains invalid data?", "exact", _exact("RequestValidationError")),  # noqa: E501
    (_DOC + "if you declare an uploaded file parameter as bytes, how do you receive the file?", "judge", _judge("FastAPI reads the whole file and you receive its contents as bytes (in memory).")),  # noqa: E501
]  # fmt: skip

# (query, category, attachment under benchmark/media/, checker, expected)
MEDIA: list[tuple[str, str, str, str, dict[str, Any]]] = [
    ("What is the total amount shown on this receipt?", "image", "receipt.png", "numeric", _num(9.75)),  # noqa: E501
    ("Which city do trains from this platform go to?", "image", "sign.png", "exact", _exact("oxford")),  # noqa: E501
    ("Which quarter has the highest value in this chart?", "image", "chart.png", "exact", _exact("Q2")),  # noqa: E501
    ("What day is the meeting room booked for?", "audio", "meeting.wav", "exact", _exact("thursday")),  # noqa: E501
    ("Which city is the caller calling from?", "audio", "caller.wav", "exact", _exact("lisbon")),
    ("By what percentage did revenue grow, according to the recording?", "audio", "revenue.wav", "numeric", _num(12, any_number=True)),  # noqa: E501
]  # fmt: skip

MEDIA_DIR = Path(__file__).resolve().parents[1] / "media"


def handwritten_items() -> list[BenchItem]:
    items: list[BenchItem] = []
    for i, (query, checker, expected) in enumerate(CHAT, 1):
        items.append(BenchItem(id=f"chat-{i:03d}", query=query, category="chat",
                               checker=checker, expected=expected))  # type: ignore[arg-type]  # fmt: skip
    for i, (query, checker, expected) in enumerate(REASONING, 1):
        items.append(BenchItem(id=f"reasoning-{i:03d}", query=query, category="reasoning",
                               checker=checker, expected=expected))  # type: ignore[arg-type]  # fmt: skip
    for i, (query, checker, expected) in enumerate(RAG, 1):
        items.append(BenchItem(id=f"rag-{i:03d}", query=query, category="rag", checker=checker,
                               expected=expected, source="fastapi-docs@0.115.0"))  # type: ignore[arg-type]  # fmt: skip
    for i, (query, category, filename, checker, expected) in enumerate(MEDIA, 1):
        # Without the generated file (e.g. audio on a machine without `say`) the item
        # stays in the set as a placeholder and is skipped by the evaluation.
        missing = not (MEDIA_DIR / filename).exists()
        items.append(BenchItem(id=f"{category}-{i:03d}", query=query, category=category,  # type: ignore[arg-type]
                               checker=checker, expected=expected, placeholder=missing,  # type: ignore[arg-type]
                               attachments=[f"benchmark/media/{filename}"],
                               source="benchmark/datasets/media.py"))  # fmt: skip
    return items
