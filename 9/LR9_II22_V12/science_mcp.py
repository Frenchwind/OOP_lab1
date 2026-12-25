"""Публикации, DOI и локальная заметка через MCP stdio."""
import json
from pathlib import Path

from mcp.server.fastmcp import FastMCP

from science_api import search_papers, verify_doi

mcp = FastMCP("science")
NOTES = Path(__file__).with_name("notes.txt")

@mcp.tool()
def search_publications(query: str, max_results: int = 5) -> str:
    """Ищет научные публикации по запросу на английском языке."""
    return json.dumps(search_papers(query, max(1, min(max_results, 8))), ensure_ascii=False)

@mcp.tool()
def check_doi(doi: str) -> bool:
    """Проверяет существование DOI."""
    return verify_doi(doi)

@mcp.tool()
def save_note(text: str) -> str:
    """Добавляет учебную заметку в локальный файл notes.txt."""
    with NOTES.open("a", encoding="utf-8") as file:
        file.write(text[:4000] + "\n")
    return "Заметка сохранена."

@mcp.prompt()
def myth_check(claim: str) -> str:
    """Шаблон запроса на проверку утверждения."""
    return f"Проверь утверждение по публикациям: {claim}. Приведи вердикт и DOI."

if __name__ == "__main__":
    mcp.run(transport="stdio")
