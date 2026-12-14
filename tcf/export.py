"""Writes/appends results to the output .xlsx file: Contacts, Skipped, Run Log sheets."""
from __future__ import annotations

import csv
import os
from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet

from tcf.filter import registered_domain
from tcf.models import ContactRow, RunLogEntry, SkippedEntry

CONTACTS_HEADERS = [
    "Team Name", "Sport", "Country", "City/Region", "Level/League", "Website",
    "Manager/Owner Name", "Role/Title", "Personal Work Email", "Generic Team Email",
    "Best Lead (if no email)", "Instagram", "Facebook", "LinkedIn", "Current Sponsors",
    "Sponsor Count", "Funding Tier (est.)", "Partnership Chance", "Sponsor Assessment",
    "Source URL(s)", "Date Collected", "Confidence", "Fit Notes", "Notes",
]
SKIPPED_HEADERS = ["URL", "Reason", "Date Collected"]
RUN_LOG_HEADERS = ["Query", "Date", "Candidates Found", "Teams Added", "Errors"]

HYPERLINK_COLUMNS = {"Website", "Source URL(s)", "Instagram", "Facebook", "LinkedIn"}


def load_suppress_list(path: str) -> tuple[set[str], set[str]]:
    emails, domains = set(), set()
    if not os.path.exists(path):
        return emails, domains
    with open(path, "r", encoding="utf-8") as f:
        for row in csv.reader(f):
            if not row or row[0].startswith("#") or row[0].lower() == "type":
                continue
            kind, value = row[0].strip().lower(), row[1].strip().lower()
            if kind == "email":
                emails.add(value)
            elif kind == "domain":
                domains.add(value)
    return emails, domains


class ExcelExporter:
    def __init__(self, output_path: str, cfg: dict):
        self.output_path = output_path
        export_cfg = cfg.get("export", {})
        self.contacts_sheet_name = export_cfg.get("output_sheet", "Contacts")
        self.skipped_sheet_name = export_cfg.get("skipped_sheet", "Skipped")
        self.run_log_sheet_name = export_cfg.get("run_log_sheet", "Run Log")

        if os.path.exists(output_path):
            self.wb = load_workbook(output_path)
            self._ensure_sheets()
        else:
            self.wb = Workbook()
            self.wb.remove(self.wb.active)
            self._create_sheet(self.contacts_sheet_name, CONTACTS_HEADERS)
            self._create_sheet(self.skipped_sheet_name, SKIPPED_HEADERS)
            self._create_sheet(self.run_log_sheet_name, RUN_LOG_HEADERS)

        self._existing_domains = self._load_existing_domains()

    def _ensure_sheets(self) -> None:
        for name, headers in (
            (self.contacts_sheet_name, CONTACTS_HEADERS),
            (self.skipped_sheet_name, SKIPPED_HEADERS),
            (self.run_log_sheet_name, RUN_LOG_HEADERS),
        ):
            if name not in self.wb.sheetnames:
                self._create_sheet(name, headers)

    def _create_sheet(self, name: str, headers: list[str]) -> Worksheet:
        ws = self.wb.create_sheet(name)
        ws.append(headers)
        for cell in ws[1]:
            cell.font = Font(bold=True)
        ws.freeze_panes = "A2"
        ws.auto_filter.ref = f"A1:{get_column_letter(len(headers))}1"
        return ws

    def _load_existing_domains(self) -> set[str]:
        ws = self.wb[self.contacts_sheet_name]
        website_col = CONTACTS_HEADERS.index("Website") + 1
        domains = set()
        for row in ws.iter_rows(min_row=2, values_only=False):
            cell = row[website_col - 1]
            url = cell.hyperlink.target if cell.hyperlink else cell.value
            if url:
                domains.add(registered_domain(str(url)))
        return domains

    def domain_already_recorded(self, domain: str) -> bool:
        return domain in self._existing_domains

    def add_contact_row(self, row: ContactRow) -> None:
        domain = registered_domain(row.website) if row.website else ""
        if domain and domain in self._existing_domains:
            return  # already recorded -- never overwritten, per Phase 1 policy
        ws = self.wb[self.contacts_sheet_name]
        values = [
            row.team_name, row.sport, row.country, row.city_region, row.level_league,
            row.website, row.manager_name, row.role_title, row.personal_email,
            row.generic_email, row.best_lead, row.instagram, row.facebook, row.linkedin,
            row.sponsors, row.sponsor_count, row.sponsor_tier, row.partnership_chance,
            row.sponsor_assessment, row.source_urls, row.date_collected, row.confidence.value,
            row.fit_notes, row.notes,
        ]
        ws.append(values)
        self._apply_hyperlinks(ws, ws.max_row)
        if domain:
            self._existing_domains.add(domain)

    def checkpoint(self) -> None:
        """Save to disk now, so an interrupted run keeps everything collected so far."""
        Path(self.output_path).parent.mkdir(parents=True, exist_ok=True)
        self.wb.save(self.output_path)

    def add_skipped(self, entry: SkippedEntry) -> None:
        ws = self.wb[self.skipped_sheet_name]
        ws.append([entry.url, entry.reason, entry.date_collected])

    def add_run_log(self, entry: RunLogEntry) -> None:
        ws = self.wb[self.run_log_sheet_name]
        ws.append([entry.query, entry.date, entry.candidates_found, entry.teams_added, entry.errors])

    def _apply_hyperlinks(self, ws: Worksheet, row_idx: int) -> None:
        for col_idx, header in enumerate(CONTACTS_HEADERS, start=1):
            if header not in HYPERLINK_COLUMNS:
                continue
            cell = ws.cell(row=row_idx, column=col_idx)
            value = cell.value
            if value and str(value).startswith("http"):
                first_url = str(value).split(";")[0].strip()
                cell.hyperlink = first_url
                cell.font = Font(color="0563C1", underline="single")

    def finalize(self) -> None:
        self._format_sheet(
            self.wb[self.contacts_sheet_name],
            wrap_cols=["Notes", "Fit Notes", "Current Sponsors", "Sponsor Assessment"],
        )
        self._format_sheet(self.wb[self.skipped_sheet_name], wrap_cols=["Reason"])
        self._format_sheet(self.wb[self.run_log_sheet_name], wrap_cols=["Errors"])
        Path(self.output_path).parent.mkdir(parents=True, exist_ok=True)
        self.wb.save(self.output_path)

    def _format_sheet(self, ws: Worksheet, wrap_cols: list[str]) -> None:
        headers = [c.value for c in ws[1]]
        wrap_indices = {headers.index(c) + 1 for c in wrap_cols if c in headers}
        for col_idx, header in enumerate(headers, start=1):
            letter = get_column_letter(col_idx)
            max_len = max([len(str(header))] + [
                len(str(row[col_idx - 1].value)) for row in ws.iter_rows(min_row=2) if row[col_idx - 1].value
            ] or [len(str(header))])
            ws.column_dimensions[letter].width = min(max(max_len + 2, 12), 50)
        if wrap_indices:
            for row in ws.iter_rows(min_row=2):
                for idx in wrap_indices:
                    row[idx - 1].alignment = Alignment(wrap_text=True, vertical="top")
