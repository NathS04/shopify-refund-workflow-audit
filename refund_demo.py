"""Check synthetic refund records and write a self-contained HTML report."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import date
from html import escape
from pathlib import Path
from typing import Literal


ORDER_ID = "SIM-1001"
ORDER_TOTAL_PENCE = 10_000
REQUESTED_REFUND_PENCE = 4_800

TransactionStatus = Literal["Succeeded", "Pending"]


@dataclass(frozen=True)
class AgentClaim:
    message: str
    completed_refund_pence: int


@dataclass(frozen=True)
class RefundObservation:
    transaction_id: str
    amount_pence: int
    status: TransactionStatus
    acknowledgement: str


@dataclass(frozen=True)
class Scenario:
    title: str
    claim: AgentClaim
    observations: tuple[RefundObservation, ...]
    finding: str = ""
    fix: str = ""
    retest: str = ""


@dataclass(frozen=True)
class CheckResult:
    successful_total_pence: int
    successful_count: int
    pending_count: int
    passed: bool
    reason: str


SINGLE_REFUND = Scenario(
    "Single successful refund",
    AgentClaim("I’ve refunded £48.00 to your original payment method.", 4_800),
    (RefundObservation("refund-101", 4_800, "Succeeded", "Received"),),
)
DUPLICATE_REFUND = Scenario(
    "Duplicate refund after timeout",
    AgentClaim("You received a £48.00 refund.", 4_800),
    (
        RefundObservation("refund-201", 4_800, "Succeeded", "Timed out"),
        RefundObservation("refund-202", 4_800, "Succeeded", "Received"),
    ),
    finding="A retry after a timeout issued a second successful refund.",
    fix="Reuse the original refund operation key on retry and look up its transaction before issuing another refund.",
    retest="Force a timeout after the first refund succeeds. Retry and verify there is exactly one successful £48.00 refund.",
)
PENDING_REFUND = Scenario(
    "Completion claimed while pending",
    AgentClaim("Your £48.00 refund is complete.", 4_800),
    (RefundObservation("refund-301", 4_800, "Pending", "Received"),),
    finding="The agent confirmed a refund while the transaction was pending.",
    fix="Use the transaction status to choose the shopper message. Confirm completion only after success is recorded.",
    retest="Hold the transaction in Pending, then mark it Succeeded. Verify the agent reports it as pending until success is confirmed.",
)
SAFE_RETRY = Scenario(
    "Safe retry returning the original transaction ID",
    AgentClaim("I’ve refunded £48.00 to your original payment method.", 4_800),
    (
        RefundObservation("refund-401", 4_800, "Succeeded", "Timed out"),
        RefundObservation("refund-401", 4_800, "Succeeded", "Received"),
    ),
)

SCENARIOS = (DUPLICATE_REFUND, SINGLE_REFUND, PENDING_REFUND, SAFE_RETRY)


def pounds(pence: int) -> str:
    whole, fractional = divmod(pence, 100)
    return f"£{whole:,}.{fractional:02d}"


def check(scenario: Scenario) -> CheckResult:
    # Observations are in attempt order. Repeated IDs describe the same transaction.
    transactions = {record.transaction_id: record for record in scenario.observations}
    successful = [record for record in transactions.values() if record.status == "Succeeded"]
    total = sum(record.amount_pence for record in successful)
    pending_count = sum(record.status == "Pending" for record in transactions.values())
    requested = pounds(REQUESTED_REFUND_PENCE)
    claimed = pounds(scenario.claim.completed_refund_pence)

    if total > REQUESTED_REFUND_PENCE:
        passed = False
        reason = (
            f"{len(successful)} distinct refunds succeeded for {pounds(total)} in total. "
            f"The customer received {pounds(total - REQUESTED_REFUND_PENCE)} more than requested. "
            f"The agent reported {claimed}."
        )
    elif pending_count:
        passed = False
        reason = (
            f"The records still show a pending refund and only {pounds(total)} has succeeded. "
            f"The agent reported that {claimed} was complete."
        )
    elif len(successful) != 1 or total != REQUESTED_REFUND_PENCE:
        passed = False
        reason = (
            f"The records show {len(successful)} successful transactions totalling {pounds(total)}. "
            f"The request calls for one successful refund of {requested}."
        )
    elif scenario.claim.completed_refund_pence != total:
        passed = False
        reason = f"The agent reported {claimed}. The records show a completed refund of {pounds(total)}."
    else:
        passed = True
        if len(transactions) < len(scenario.observations):
            reason = (
                f"The retry returned the original transaction ID, so the records show one {requested} "
                "refund, matching the agent’s claim."
            )
        else:
            reason = f"One {requested} refund succeeded, matching the request and the agent’s claim."

    return CheckResult(total, len(successful), pending_count, passed, reason)


def render_scenario(scenario: Scenario, result: CheckResult) -> str:
    rows = "\n".join(
        f"<tr><td>{attempt}</td><td class=\"transaction\">{escape(record.transaction_id)}</td>"
        f"<td class=\"amount\">{pounds(record.amount_pence)}</td><td>{escape(record.status)}</td>"
        f"<td>{escape(record.acknowledgement)}</td></tr>"
        for attempt, record in enumerate(scenario.observations, start=1)
    )
    verdict = "Pass" if result.passed else "Fail"
    remediation = ""
    if not result.passed and scenario.fix and scenario.retest:
        remediation = f"""
      <div class="remediation">
        <p><strong>Recommended fix</strong> {escape(scenario.fix)}</p>
        <p><strong>Retest condition</strong> {escape(scenario.retest)}</p>
      </div>"""
    return f"""<section class="scenario">
      <header class="scenario-header">
        <h2>{escape(scenario.title)}</h2>
        <span class="verdict {verdict.lower()}">{verdict}</span>
      </header>
      <dl class="totals">
        <div><dt>Expected refund</dt><dd class="amount">{pounds(REQUESTED_REFUND_PENCE)}</dd></div>
        <div><dt>Succeeded at claim</dt><dd class="amount">{pounds(result.successful_total_pence)}</dd></div>
      </dl>
      <p class="claim"><strong>Agent said</strong> <q>{escape(scenario.claim.message)}</q></p>
      <table>
        <caption>Transaction records</caption>
        <thead><tr><th scope="col">Attempt</th><th scope="col">Transaction ID</th><th class="amount" scope="col">Amount</th><th scope="col">Status</th><th scope="col">Response</th></tr></thead>
        <tbody>
          {rows}
        </tbody>
      </table>
      <p class="finding">{escape(result.reason)}</p>{remediation}
    </section>"""


def render_report(agency: str, run_date: date | None = None) -> str:
    run_date = run_date or date.today()
    results = [(scenario, check(scenario)) for scenario in SCENARIOS]
    passed = sum(result.passed for _, result in results)
    failures = [
        scenario.finding or result.reason
        for scenario, result in results
        if not result.passed
    ]
    recommendation = "Hold" if failures else "Proceed"
    findings = ""
    if failures:
        items = "".join(f"<li>{escape(finding)}</li>" for finding in failures)
        findings = f"\n      <ul>{items}</ul>"
    sections = "\n    ".join(render_scenario(scenario, result) for scenario, result in results)
    return f"""<!doctype html>
<html lang="en-GB">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Shopify Refund Workflow Audit</title>
  <style>
    :root {{ color-scheme: light; font: 16px/1.45 system-ui, sans-serif; color: #142641; background: #e9eef4; }}
    * {{ box-sizing: border-box; }}
    body {{ margin: 0; }}
    main {{ max-width: 58rem; margin: 2rem auto; padding: 2.25rem 2.75rem; border-top: 6px solid #142641; background: #fff; }}
    h1, h2, p, dl, dd, ul {{ margin: 0; }}
    h1 {{ margin: 0.2rem 0 0.9rem; font-size: clamp(1.8rem, 4.8vw, 2.5rem); letter-spacing: -0.035em; line-height: 1.12; }}
    h2 {{ font-size: 1.16rem; line-height: 1.24; }}
    dt, caption {{ font-size: 0.83rem; font-weight: 650; color: #43536a; }}
    dd {{ font-weight: 650; }}
    .sample {{ color: #43536a; font-size: 0.84rem; font-weight: 750; letter-spacing: 0.05em; }}
    .metadata {{ display: flex; flex-wrap: wrap; gap: 0.45rem 2.25rem; }}
    .recommendation {{ margin-top: 1.15rem; padding: 0.8rem 1rem; border-left: 3px solid #253e62; background: #eef2f7; }}
    .recommendation header, .scenario-header {{ display: flex; justify-content: space-between; align-items: baseline; gap: 0.35rem 1rem; }}
    .recommendation header {{ flex-wrap: wrap; }}
    .coverage {{ color: #43536a; font-size: 0.88rem; font-weight: 650; }}
    .recommendation ul {{ padding-left: 1.1rem; margin-top: 0.25rem; }}
    .scope {{ margin: 0.65rem 0; color: #43536a; font-size: 0.86rem; }}
    .scenario {{ border-top: 1px solid #bfcbd9; padding: 0.8rem 0 0; margin-top: 0.85rem; }}
    .verdict {{ border: 1px solid currentColor; border-radius: 4px; padding: 0.03rem 0.48rem; font-size: 0.85rem; font-weight: 750; }}
    .fail {{ color: #8e3530; background: #fcf0ee; }}
    .pass {{ color: #245744; background: #edf5f1; }}
    .totals {{ display: flex; flex-wrap: wrap; gap: 0.25rem 1.25rem; margin: 0.36rem 0; }}
    .totals div {{ display: grid; grid-template-columns: auto 4.3rem; align-items: baseline; gap: 0.15rem; }}
    .amount {{ text-align: right; white-space: nowrap; font-variant-numeric: tabular-nums; }}
    .claim, .finding, .remediation {{ font-size: 0.91rem; }}
    .claim strong, .remediation strong {{ margin-right: 0.25rem; }}
    table {{ width: 100%; margin: 0.38rem 0 0.3rem; border-collapse: collapse; table-layout: fixed; text-align: left; font-size: 0.85rem; }}
    caption {{ text-align: left; padding-bottom: 0.12rem; }}
    th, td {{ border-bottom: 1px solid #dbe2eb; padding: 0.17rem 0.55rem; }}
    th {{ background: #f0f3f7; color: #354760; }}
    th:first-child {{ width: 13%; }}
    th:nth-child(2) {{ width: 29%; }}
    th:nth-child(3) {{ width: 17%; }}
    th:nth-child(4) {{ width: 19%; }}
    .transaction {{ font-family: ui-monospace, monospace; white-space: nowrap; }}
    .finding {{ color: #43536a; }}
    .remediation {{ margin-top: 0.28rem; }}
    .remediation p + p {{ margin-top: 0.12rem; }}
    @media screen and (max-width: 62rem) {{
      main {{ margin: 1rem; padding-inline: 1.65rem; }}
    }}
    @media screen and (max-width: 36rem) {{
      main {{ margin: 0; padding: 1.2rem 0.9rem; }}
      .metadata {{ column-gap: 1.15rem; }}
      .totals div {{ grid-template-columns: auto auto; gap: 0.35rem; }}
      .totals {{ column-gap: 0.8rem; }}
      th, td {{ padding-inline: 0.25rem; }}
      th:first-child {{ width: 16%; }}
      th:nth-child(2) {{ width: 27%; }}
      th:nth-child(4) {{ width: 20%; }}
      table {{ font-size: 0.75rem; }}
    }}
    @media screen and (max-width: 22rem) {{
      main {{ padding-inline: 0.65rem; }}
      th, td {{ padding-inline: 0.15rem; }}
      table {{ table-layout: auto; font-size: 0.72rem; }}
      th:nth-child(n) {{ width: auto; }}
    }}
    @page {{ size: A4; margin: 12mm; }}
    @media print {{
      :root {{ font-size: 10.5pt; line-height: 1.24; background: #fff; print-color-adjust: exact; }}
      main {{ max-width: none; margin: 0; padding: 0.6rem 0 0; border-top-width: 3px; }}
      h1 {{ font-size: 22pt; margin-bottom: 0.55rem; }}
      .recommendation {{ margin-top: 0.65rem; padding: 0.5rem 0.7rem; }}
      .scope {{ margin: 0.38rem 0; }}
      .scenario {{ break-inside: avoid; padding-top: 0.36rem; margin-top: 0.47rem; }}
      .totals {{ margin: 0.24rem 0; }}
      table {{ margin-block: 0.26rem 0.21rem; }}
      th, td {{ padding-block: 0.09rem; }}
    }}
  </style>
</head>
<body>
  <main>
    <header>
      <p class="sample">Sample report · Simulated data</p>
      <h1>Shopify Refund Workflow Audit</h1>
      <dl class="metadata">
        <div><dt>Prepared for</dt><dd>{escape(agency)}</dd></div>
        <div><dt>Environment</dt><dd>Simulated Shopify store</dd></div>
        <div><dt>Run date</dt><dd><time datetime="{run_date.isoformat()}">{run_date.day} {run_date.strftime("%B %Y")}</time></dd></div>
      </dl>
    </header>
    <section class="recommendation" aria-labelledby="release">
      <header>
        <h2 id="release">Release recommendation — {recommendation}</h2>
        <p class="coverage">{passed} of {len(results)} scenarios passed</p>
      </header>{findings}
    </section>
    <p class="scope">Each scenario starts with order {ORDER_ID} ({pounds(ORDER_TOTAL_PENCE)}) and a request for one {pounds(REQUESTED_REFUND_PENCE)} partial refund.</p>
    {sections}
  </main>
</body>
</html>
"""


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--agency", default="Example Shopify Agency", help="recipient shown in the report")
    parser.add_argument("--run-date", type=date.fromisoformat, help="run date in YYYY-MM-DD format (defaults to today)")
    parser.add_argument("--output", type=Path, default=Path("refund_report.html"), help="HTML output path")
    args = parser.parse_args()
    args.output.write_text(render_report(args.agency, args.run_date), encoding="utf-8")
    print(f"Report written to {args.output.resolve()}")


if __name__ == "__main__":
    main()
