"""Shared operations used by HTTP and MCP."""

from .config import Settings
from . import imports, search as page_search


class Application:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def list_imports(self) -> list[dict]:
        return imports.list_imports(self.settings)

    def import_pdf(self, filename: str, content: bytes, fields: dict[str, str]):
        return imports.import_pdf(self.settings, filename, content, fields)

    def get_import(self, file_id: str) -> dict:
        return imports.get_import(self.settings, file_id)

    def original_path(self, file_id: str):
        return imports.original_path(self.settings, file_id)

    def search(self, query: str) -> dict:
        return page_search.search(self.settings, query)

    def get_passage(self, passage_id: str) -> dict:
        return page_search.get_passage(self.settings, passage_id)
