import json
import os
import html
from datetime import datetime, timezone
from urllib.parse import urlsplit

import httpx
from storage import ROOT

PROMPT = (ROOT / "system_prompt.txt").read_text()
ENDPOINT = "https://api.deepseek.com/chat/completions"


def model_key():
    return os.getenv("DEEPSEEK_API_KEY", "").strip()


def request_body(messages, stream):
    return dict(
        model=os.getenv("DEEPSEEK_MODEL") or "deepseek-flash",
        messages=messages,
        stream=stream,
        thinking={"type": "disabled"},
    )


async def completion(messages, structured=False):
    body = request_body(messages, False)
    if structured:
        body["response_format"] = {"type": "json_object"}
    async with httpx.AsyncClient(timeout=60) as client:
        response = await client.post(
            ENDPOINT, headers={"Authorization": "Bearer " + model_key()}, json=body
        )
        response.raise_for_status()
        return response.json()["choices"][0]["message"]["content"]


async def stream_model(messages):
    async with httpx.AsyncClient(timeout=60) as client:
        async with client.stream(
            "POST",
            ENDPOINT,
            headers={"Authorization": "Bearer " + model_key()},
            json=request_body(messages, True),
        ) as response:
            response.raise_for_status()
            async for line in response.aiter_lines():
                if not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if data == "[DONE]":
                    return
                for choice in json.loads(data).get("choices", []):
                    if choice.get("finish_reason") in ("length", "content_filter"):
                        raise ValueError("incomplete response")
                    token = choice["delta"].get("content")
                    if token:
                        yield token
            raise ValueError("incomplete stream")


def search_provider():
    selected = os.getenv("SEARCH_PROVIDER", "").strip().lower()
    if selected == "stackoverflow":
        return selected
    if selected in ("", "tavily") and os.getenv("TAVILY_API_KEY", "").strip():
        return "tavily"
    return ""


async def search_web(query):
    async with httpx.AsyncClient(timeout=25) as client:
        if search_provider() == "stackoverflow":
            response = await client.get(
                "https://api.stackexchange.com/2.3/search/advanced",
                params={
                    "site": "stackoverflow",
                    "q": query,
                    "sort": "creation",
                    "order": "desc",
                    "pagesize": 5,
                },
            )
            response.raise_for_status()
            results = []
            for item in response.json()["items"]:
                title = html.unescape(item["title"])
                posted = datetime.fromtimestamp(
                    item["creation_date"], timezone.utc
                ).date()
                if urlsplit(item["link"]).hostname == "stackoverflow.com":
                    results.append(
                        (
                            title,
                            f"{posted} · {title}（{item['answer_count']} 个回答）",
                            item["link"],
                        )
                    )
            return results
        response = await client.post(
            "https://api.tavily.com/search",
            headers={"Authorization": "Bearer " + os.environ["TAVILY_API_KEY"]},
            json={"query": query, "max_results": 5},
        )
        response.raise_for_status()
        return [
            (r["title"], r["content"][:1400], r["url"])
            for r in response.json()["results"]
            if urlsplit(r["url"]).scheme in ("https", "http")
            and urlsplit(r["url"]).hostname
        ]
