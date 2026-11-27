"""Shared operations used by HTTP and MCP."""

from .config import Settings
from . import amendments, effective_dates, imports, replacements, search as page_search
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

    def list_amendments(self, file_id: str) -> list[dict]:
        return amendments.list_for_card(self.settings, file_id)

    def list_amended_cards(self, file_id: str) -> list[dict]:
        return amendments.list_amended_cards(self.settings, file_id)

    def count_amendments(self, file_id: str) -> int:
        return amendments.count_for_card(self.settings, file_id)

    def amendment_pages(self, file_id: str) -> list[dict]:
        return amendments.page_options(self.settings, file_id)

    def amendment_page(self, file_id: str, number: str) -> dict:
        return amendments.editor_page(self.settings, file_id, number)

    def get_amendment(self, file_id: str, relation_id: str) -> dict:
        return amendments.get_for_edit(self.settings, file_id, relation_id)

    def save_amendment(self, file_id: str, fields: dict[str, str], relation_id: str | None = None) -> str:
        return amendments.save(self.settings, file_id, fields, relation_id)

    def delete_amendment(self, file_id: str, relation_id: str) -> None:
        amendments.delete(self.settings, file_id, relation_id)

    def replacement_editor(self, file_id: str, relation_id: str) -> dict:
        return replacements.editor_context(self.settings, file_id, relation_id)

    def save_replacement(self, file_id: str, relation_id: str, fields: dict[str, str]) -> None:
        replacements.save_selection(self.settings, file_id, relation_id, fields)

    def confirm_replacement(self, file_id: str, relation_id: str, selection_id: str) -> None:
        replacements.confirm(self.settings, file_id, relation_id, selection_id)

    def date_confirmations(self, file_id: str, relation_id: str) -> dict:
        return effective_dates.admin_context(self.settings, file_id, relation_id)

    def save_date_confirmation(self, file_id: str, relation_id: str, fields: dict[str, str],
                               confirmation_id: str | None = None) -> str:
        return effective_dates.save(self.settings, file_id, relation_id, fields, confirmation_id)

    def withdraw_date_confirmation(self, file_id: str, relation_id: str, confirmation_id: str) -> None:
        effective_dates.withdraw(self.settings, file_id, relation_id, confirmation_id)

    def search(self, query: str) -> dict:
        return page_search.search(self.settings, query)

    def get_passage(self, passage_id: str) -> dict:
        return page_search.get_passage(self.settings, passage_id)
