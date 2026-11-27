"""Shared operations used by HTTP and MCP."""

from .config import Settings
from . import imports, search as page_search
from . import deletion


class Application:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def list_imports(self) -> list[dict]:
        return imports.list_imports(self.settings)

    def import_pdf(self, filename: str, content: bytes, fields: dict[str, str]):
        return imports.import_pdf(self.settings, filename, content, fields)

    def get_import(self, file_id: str) -> dict:
        return imports.get_import(self.settings, file_id)

    def update_metadata(self, file_id: str, fields: dict[str, str]) -> None:
        imports.update_metadata(self.settings, file_id, fields)

    def original_path(self, file_id: str):
        return imports.original_path(self.settings, file_id)

    def open_original(self, file_id: str):
        return imports.open_original(self.settings, file_id)

    def delete_document(self, file_id: str) -> None:
        deletion.delete_document(self.settings, file_id)

    def deletion_pending(self, file_id: str) -> bool:
        return deletion.deletion_pending(self.settings, file_id)

    def search(self, query: str) -> dict:
        return page_search.search(self.settings, query)

    def get_passage(self, passage_id: str) -> dict:
        return page_search.get_passage(self.settings, passage_id)
