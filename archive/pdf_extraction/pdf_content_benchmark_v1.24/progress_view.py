"""Page-level UI state driven by preparation, extraction and audit events."""

from dataclasses import dataclass, field
from html import escape
import re


@dataclass
class PageState:
    preparation: str = "queued"
    extraction: dict = field(default_factory=dict)
    audit: str = "queued"
    final: str | None = None
    message: str = ""
    audit_request: dict = field(default_factory=dict)


class RunProgress:
    """Count stage completions once; keep final export in the total denominator.

    A green page means accepted delivery, not merely a successful API response.
    The percentage measures completed work, including failed/skipped work; page
    colors separately indicate the result. This is not a remaining-time estimate.
    """

    def __init__(self, case_ids, *, two_pass=True, automatic_delivery=False):
        self.case_ids = list(case_ids)
        self.two_pass = two_pass
        self.automatic_delivery = automatic_delivery
        self.pages = {}
        self.prepared = set()
        self.extracted = set()
        self.audited = set()
        self.finalized = False
        self.message = "Preparing document"

    def ensure_pages(self, total):
        if type(total) is int and total > 0:
            for number in range(1, total + 1):
                self.pages.setdefault(number, PageState(extraction={case: "queued" for case in self.case_ids}))

    def update(self, event):
        self.ensure_pages(event.get("total_pages"))
        self.message = event.get("message", self.message)
        phase = event.get("phase")
        numbers = []
        if type(event.get("pdf_page_number")) is int:
            numbers.append(event["pdf_page_number"])
        for identity in event.get("page_ids", []):
            if isinstance(identity, str) and re.fullmatch(r"P\d+", identity):
                numbers.append(int(identity[1:]))
        for number in set(numbers):
            if number not in self.pages:
                continue
            page = self.pages[number]
            page.message = str(event.get("message", ""))[:500]
            if phase == "page_preparation_started":
                page.preparation = "running"
            elif phase == "preparation":
                page.preparation = "failed" if event.get("page_status") == "failed" else "complete"
                self.prepared.add(number)
            elif phase == "page_finished":
                case = event.get("case_id")
                if case in self.case_ids:
                    page.extraction[case] = event.get("page_status", "failed")
                    self.extracted.add((case, number))
                if not self.two_pass and all((case, number) in self.extracted for case in self.case_ids):
                    page.final = "accepted" if all(s == "complete" for s in page.extraction.values()) else "failed"
            elif phase == "verification_finished":
                page.audit = event.get("status", "failed")
                page.final = "accepted" if page.audit == "accepted" else (
                    "delivery_pending" if getattr(self, "automatic_delivery", False) else "failed")
                self.audited.add(number)
            elif event.get("stage") == "source_page_verification":
                # Failed attempts may retry. Only verification_finished is final.
                page.audit = "running"
                page.final = None
                page.audit_request = {key: event.get(key) for key in
                    ("phase", "attempt", "elapsed_seconds", "timeout_seconds")}
            elif event.get("stage") == "pdf_content_transcription":
                case = event.get("case_id")
                if case in self.case_ids and (case, number) not in self.extracted:
                    page.extraction[case] = "running"
        if phase == "comparison_finished":
            for number in event.get("accepted_pages", []):
                if number in self.pages:
                    self.pages[number].audit = "source_checked"
                    self.pages[number].final = "accepted"
                    self.audited.add(number)
        if phase == "verification_queued":
            for number in event.get("pdf_page_numbers", []):
                if number in self.pages:
                    self.pages[number].audit = "queued"
                    self.pages[number].final = None

    @property
    def fraction(self):
        if self.finalized:
            return 1.0
        total = len(self.pages) * (1 + len(self.case_ids) + int(self.two_pass)) + 1
        done = len(self.prepared) + len(self.extracted) + (len(self.audited) if self.two_pass else 0)
        return min(done / total, .999)

    def finish(self, run):
        self.ensure_pages(run.get("document", {}).get("total_pdf_pages", 0))
        workflow = run.get("workflow")
        for number, state in self.pages.items():
            self.prepared.add(number)
            if state.preparation != "failed":
                state.preparation = "complete"
            for model in run.get("models", []):
                value = next((p for p in model["document"]["pages"] if p["pdf_page_number"] == number), None)
                case = model["case_id"]
                if case in self.case_ids:
                    state.extraction[case] = value["status"] if value else "failed"
                    self.extracted.add((case, number))
            if workflow:
                selection = workflow.get("selections", {}).get(str(number), {})
                state.final = "accepted" if selection.get("accepted") else "failed"
                delivery = workflow.get("delivery", {})
                if workflow.get("delivery_finalized") and delivery.get("policy") == "automatic_best_effort_v1":
                    state.final = ("delivery_failed" if number in delivery.get("failed_pages", []) else
                        "delivered_with_warnings" if number in delivery.get("warning_pages", []) else "accepted")
                state.audit = "accepted" if selection.get("accepted") else "unresolved"
                state.message = selection.get("reason", "Page was not accepted")
                self.audited.add(number)
            else:
                state.final = "accepted" if state.extraction and all(s == "complete" for s in state.extraction.values()) else "failed"
        self.finalized = True
        self.message = "Finished"

    def fail(self, message):
        self.finalized = True
        self.message = "Stopped: " + str(message)
        for state in self.pages.values():
            if state.final != "accepted":
                state.final = "failed"
                state.message = str(message)

    @classmethod
    def from_run(cls, run):
        cases = run.get("workflow", {}).get("raw_case_ids") or [m["case_id"] for m in run.get("models", [])]
        from .delivery import automatic
        state = cls(cases, two_pass="workflow" in run, automatic_delivery=automatic(run))
        state.finish(run)
        return state

    def tile(self, number):
        page = self.pages[number]
        if page.final == "accepted":
            return "green", "Finished"
        if page.final == "delivered_with_warnings":
            return "green", "Finished · warnings"
        if page.final == "delivery_failed":
            return "red", "Failed"
        if page.final == "delivery_pending" or (page.final == "failed" and not self.finalized
                and getattr(self, "automatic_delivery", False)):
            return "yellow", "Finalizing · warnings"
        if page.final == "failed":
            return "red", "Needs attention"
        if page.audit == "running":
            request = getattr(page, "audit_request", {})
            return "yellow", "Audit slow" if (request.get("elapsed_seconds") or 0) >= 120 else "Auditing"
        if "running" in page.extraction.values():
            return "yellow", "Extracting"
        if page.preparation == "running":
            return "yellow", "Preparing"
        if page.preparation == "failed":
            return "red", "Prep failed"
        if all((case, number) in self.extracted for case in self.case_ids) and self.case_ids:
            return "yellow", "Checking" if self.two_pass else "Finishing"
        return "gray", "Queued" if page.preparation == "queued" else "Prepared"

    def counts(self):
        colors = [self.tile(n)[0] for n in self.pages]
        return {color: colors.count(color) for color in ("gray", "yellow", "green", "red")}

    def bar_label(self):
        counts = self.counts()
        return (f"Overall progress · {self.fraction:.0%} · {counts['green']}/{len(self.pages)} pages finished"
                + (f" · {counts['red']} " + ("failed" if getattr(self, "automatic_delivery", False) else "need attention")
                   if counts["red"] else ""))

    def html(self):
        styles = {"gray": ("#f1f5f9", "#64748b"), "yellow": ("#fef3c7", "#b45309"),
                  "green": ("#dcfce7", "#15803d"), "red": ("#fee2e2", "#b91c1c")}
        cells = []
        for number, page in self.pages.items():
            color, label = self.tile(number)
            background, border = styles[color]
            details = f"PDF page {number} · {label}. " + page.message
            cells.append(f'<div data-pdf-page="{number}" data-state="{color}" title="{escape(details, quote=True)}" '
                f'aria-label="PDF page {number}: {label}" style="background:{background};border:1px solid {border};'
                'border-radius:7px;padding:8px 4px;text-align:center;color:#172033;font-size:12px">'
                f'<strong>Page {number}</strong><br>{label}</div>')
        legend = ('Gray: queued · Yellow: processing, auditing or finalizing · Green: delivered · Red: failed'
            if getattr(self, "automatic_delivery", False) else
            'Gray: queued · Yellow: processing or auditing · Green: finished · Red: failed or needs attention')
        return ('<div style="display:grid;grid-template-columns:repeat(auto-fill,minmax(86px,1fr));gap:6px;margin:8px 0">'
                + "".join(cells) + '</div><div style="font-size:12px;color:#64748b">'
                + legend + '</div>')
