import json
import os
import time
from datetime import datetime
from typing import Any, Dict, List

import requests
import streamlit as st

ANTHROPIC_ENDPOINT = "https://api.anthropic.com/v1/messages"
MODEL_NAME = "claude-opus-4-1-20250805"


def sleep(ms: int) -> None:
    time.sleep(ms / 1000)


def opus(prompt: str, api_key: str, system: str = "", max_tokens: int = 8000) -> str:
    headers = {
        "x-api-key": api_key,
        "anthropic-version": "2023-06-01",
        "content-type": "application/json",
    }

    payload = {
        "model": MODEL_NAME,
        "max_tokens": max_tokens,
        "messages": [{"role": "user", "content": prompt}],
    }
    if system:
        payload["system"] = system

    for attempt in range(1, 5):
        try:
            res = requests.post(ANTHROPIC_ENDPOINT, headers=headers, json=payload, timeout=180)
            data = res.json()
            if res.status_code >= 400:
                err = data.get("error", {})
                if err.get("type") == "overloaded_error":
                    sleep(attempt * 8000)
                    continue
                raise RuntimeError(err.get("message", f"API error {res.status_code}"))

            text = "".join(block.get("text", "") for block in data.get("content", []))
            if not text.strip():
                raise RuntimeError("Empty response")
            return text
        except Exception:
            if attempt == 4:
                raise
            sleep(attempt * 3000)

    raise RuntimeError("Failed after retries")


def generate_outline(title: str, idea: str, genre: str, language: str, num_chapters: int, api_key: str) -> List[Dict[str, Any]]:
    prompt = f'''Create a detailed table of contents for a {genre} book titled "{title}".
Language: {language}
Number of chapters: {num_chapters}
Book concept: {idea[:600]}

Return ONLY a JSON array, no markdown, no explanation:
[{{"number":1,"title":"Chapter title","summary":"2-sentence chapter summary"}},...]

Include exactly {num_chapters} chapters. Make each chapter title specific and compelling.'''

    text = opus(
        prompt,
        api_key=api_key,
        system="Expert book architect. Output ONLY valid JSON array, nothing else.",
        max_tokens=4000,
    )

    try:
        clean = text.replace("```json", "").replace("```", "").strip()
        match_start = clean.find("[")
        match_end = clean.rfind("]")
        if match_start != -1 and match_end != -1:
            chapters = json.loads(clean[match_start : match_end + 1])
            if isinstance(chapters, list) and chapters:
                return chapters
    except Exception:
        pass

    return [
        {"number": i + 1, "title": f"Chapter {i + 1}", "summary": ""}
        for i in range(num_chapters)
    ]


def generate_chapter(ch: Dict[str, Any], book_info: Dict[str, Any], idea: str, prev_summary: str, api_key: str) -> str:
    prompt = f'''Write Chapter {ch["number"]}: "{ch["title"]}" for the {book_info["genre"]} book "{book_info["title"]}" by {book_info["author_name"]}.
Language: {book_info["language"]} | Style: {book_info["writing_style"]}
Book premise: {idea[:400]}
Chapter focus: {ch.get("summary") or ch["title"]}
{f"Previous chapter ended with: {prev_summary}" if prev_summary else ""}

STRICT REQUIREMENTS:
• Write a COMPLETE, DENSE chapter — minimum 1,500 words
• Every paragraph must be 5–8 sentences minimum — NO short paragraphs
• NO bullet points, NO numbered lists, NO headers, NO markdown formatting
• Write in flowing, rich, continuous prose only
• Language must be {book_info["language"]} throughout, without exception
• Begin the text directly — do NOT write the chapter title at the start
• End with a strong, complete conclusion that wraps up this chapter's ideas'''

    return opus(
        prompt,
        api_key=api_key,
        system=f'Elite {book_info["genre"]} author writing in {book_info["language"]}. Dense, complete prose.',
        max_tokens=8000,
    ).strip()


def build_html(book: Dict[str, Any]) -> str:
    toc_items = "".join(
        f'<div style="margin-bottom:10px"><b>{str(ch["number"]).zfill(2)}</b> — {ch["title"]}</div>'
        for ch in book["chapters"]
    )

    chapters_html = ""
    for ch in book["chapters"]:
        paragraphs = [p.strip() for p in ch.get("content", "").split("\n\n") if len(p.strip()) > 20]
        p_html = "".join(f"<p>{p.replace(chr(10), ' ')}</p>" for p in paragraphs)
        chapters_html += f'<section><h2>Chapter {ch["number"]}: {ch["title"]}</h2>{p_html}</section><hr/>'

    return f"""<!doctype html>
<html lang=\"{book['language']}\"><head><meta charset=\"utf-8\"/><title>{book['title']}</title>
<style>body{{font-family:Georgia,serif;max-width:780px;margin:40px auto;line-height:1.8;padding:0 20px}}h1,h2{{font-family:Arial,sans-serif}}hr{{margin:36px 0}}</style>
</head><body>
<h1>{book['title']}</h1><div>By {book['author_name']}</div><h3>Table of Contents</h3>{toc_items}<hr/>{chapters_html}</body></html>"""


def init_state() -> None:
    st.session_state.setdefault("books", [])
    st.session_state.setdefault("generating", False)


def main() -> None:
    st.set_page_config(page_title="OminiBooks Streamlit", layout="wide")
    init_state()

    st.title("📚 OMINIBOOKS — Streamlit Edition")
    st.caption("حوّلت لك الفكرة لتشتغل مباشرة على Streamlit.")

    api_key = st.sidebar.text_input(
        "Anthropic API Key",
        type="password",
        value=os.getenv("ANTHROPIC_API_KEY", ""),
        help="Required to generate outline and chapters.",
    )

    with st.form("book_form"):
        col1, col2 = st.columns(2)
        with col1:
            title = st.text_input("Book Title", placeholder="The Art of Focus")
            author_name = st.text_input("Author Name", value="Unknown Author")
            genre = st.selectbox("Genre", ["Non-Fiction", "Fiction", "Business", "Self-Help", "Technology"])
        with col2:
            language = st.selectbox("Language", ["English", "Arabic", "French", "Spanish", "German"])
            writing_style = st.selectbox("Writing Style", ["Professional", "Academic", "Creative", "Conversational"])
            num_chapters = st.number_input("Chapters", min_value=1, max_value=50, value=5, step=1)

        idea = st.text_area("Book Idea", height=180, placeholder="Describe themes, target audience, key arguments...")
        submitted = st.form_submit_button("⚡ Generate Book")

    if submitted:
        if not title.strip() or not idea.strip() or not api_key.strip():
            st.error("Please provide title, idea, and API key.")
        else:
            st.session_state.generating = True
            progress = st.progress(0)
            log = st.empty()
            book_info = {
                "title": title.strip(),
                "author_name": author_name.strip() or "Unknown Author",
                "genre": genre,
                "language": language,
                "writing_style": writing_style,
                "num_chapters": int(num_chapters),
            }

            try:
                log.info("Generating outline...")
                chapters = generate_outline(title, idea, genre, language, int(num_chapters), api_key)
                progress.progress(10)

                book = {
                    **book_info,
                    "idea": idea,
                    "created_at": datetime.utcnow().isoformat(),
                    "chapters": [
                        {"number": ch.get("number", i + 1), "title": ch.get("title", f"Chapter {i + 1}"), "summary": ch.get("summary", ""), "content": ""}
                        for i, ch in enumerate(chapters)
                    ],
                }

                prev_summary = ""
                for i, ch in enumerate(book["chapters"]):
                    log.info(f'Writing chapter {ch["number"]}: {ch["title"]}')
                    content = generate_chapter(ch, book_info, idea, prev_summary, api_key)
                    ch["content"] = content
                    prev_summary = " ".join(content.split()[-80:])
                    progress.progress(10 + int(((i + 1) / len(book["chapters"])) * 90))

                st.session_state.books.insert(0, book)
                st.success("Book generated successfully.")
            except Exception as exc:
                st.error(f"Generation failed: {exc}")
            finally:
                st.session_state.generating = False

    st.subheader("My Library")
    if not st.session_state.books:
        st.write("No books yet.")
    else:
        for idx, b in enumerate(st.session_state.books):
            with st.expander(f"{b['title']} — {b['author_name']} ({b['num_chapters']} chapters)", expanded=(idx == 0)):
                total_words = sum(len((ch.get("content") or "").split()) for ch in b["chapters"])
                st.caption(f"{b['genre']} · {b['language']} · {total_words:,} words")
                html = build_html(b)
                st.download_button(
                    label="Download HTML",
                    data=html,
                    file_name=f"{b['title'].replace(' ', '_')}.html",
                    mime="text/html",
                    key=f"dl_{idx}",
                )


if __name__ == "__main__":
    main()
