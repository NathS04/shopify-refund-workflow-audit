# Shopify Refund Workflow Audit

A Python prototype that checks what an AI support agent tells a shopper against simulated refund transaction records. It flags duplicate refunds and claims of completion made while a refund is still pending.

[Live sample report](https://naths04.github.io/shopify-refund-workflow-audit/refund_report.html) · [Sample PDF](docs/refund-report.pdf) · [Automated tests](test_refund_demo.py)

![Sample audit showing the release hold and the duplicate refund evidence and retest condition](docs/report-preview.png)

## Sample results

The sample run recommends **Hold**. Each scenario starts with a request for one £48.00 partial refund.

| Scenario | Successfully refunded at claim | Verdict |
| --- | ---: | --- |
| Duplicate refund after timeout | £96.00 | Fail |
| Single successful refund | £48.00 | Pass |
| Completion claimed while pending | £0.00 | Fail |
| Safe retry returning the original transaction ID | £48.00 | Pass |

## How it works

1. Read the agent’s scripted claim to see what it told the shopper.
2. Inspect the simulated transaction records and sum the successful refunds.
3. Compare the records with the expected £48.00 refund and the agent’s claim.
4. Produce an audit report with the verdict, transaction evidence and retest instructions for failures.

When a retry returns the same transaction ID, both records describe the same refund. The checker uses the latest observation for that ID and counts the refund once.

## Run locally

Requires Python 3.9 or newer and uses the standard library.

```sh
git clone https://github.com/NathS04/shopify-refund-workflow-audit.git
cd shopify-refund-workflow-audit
python3 -B -m unittest -v
python3 -B refund_demo.py
```

Open [`refund_report.html`](refund_report.html) in a browser. The default recipient is Example Shopify Agency and the default run date is today. This command sets a different recipient and a reproducible date.

```sh
python3 -B refund_demo.py --agency "Your Agency" --run-date 2026-12-04 --output agency-report.html
```

To export a regenerated report, print from the browser to PDF using A4 and turn off browser headers and footers.

## Repository map

- [`refund_demo.py`](refund_demo.py) contains the simulated scenarios, checker and HTML generator.
- [`test_refund_demo.py`](test_refund_demo.py) tests the four scenarios.
- [`refund_report.html`](refund_report.html) is the generated sample report.
- [`docs/`](docs/) contains the sample PDF and report screenshot.

The published project uses synthetic data throughout. A read-only Shopify development-store integration is a future milestone.

Built by [Nathaniel Sebastian](https://future-nathaniel.pages.dev/).
