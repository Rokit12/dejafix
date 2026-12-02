# Flowbase troubleshooting: data, scheduling and billing

## CSV import stuck at 99%
Symptom: CSV imports reach 99% and never finish; no error is shown.
Cause: the file is UTF-16 or has a byte-order mark (BOM), typically from Excel "Unicode text" export.
Fix: re-save the file as "CSV UTF-8" (no BOM) and import again, or enable "Legacy importer" under Imports > Advanced.

## Scheduled workflows run an hour late
Symptom: after a daylight-saving change, scheduled runs start one hour late (or early).
Cause: the workflow schedule uses a fixed UTC offset (for example UTC-05:00) instead of a time zone.
Fix: Workflow > Schedule > Time zone, choose the IANA zone (for example America/Detroit) instead of a fixed offset.

## Workflow emails landing in spam
Symptom: emails sent by workflows from a custom domain go to recipients' spam folders.
Cause: DKIM is not set up for the sending domain.
Fix: Settings > Email domains > Verify, add the two DKIM CNAME records shown to your DNS, wait for verification (up to 24 hours).

## Invoice missing VAT number
Symptom: invoice PDFs do not show the customer's VAT number.
Cause: the VAT number was added after the invoice was generated, or under the wrong billing entity.
Fix: Billing > Tax settings, add the VAT number to the billing entity, then "Regenerate invoice" for the affected months.
