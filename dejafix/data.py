"""Synthetic support tickets for "Flowbase", a workflow-automation SaaS.

12 recurring issues x 3 tickets (first report, paraphrased repeat, and a
repeat that is often in Spanish or French), plus 4 one-off tickets, = 40.
10 issues are covered by the product docs; 2 are not, so a human specialist
has to solve them the first time. Ground truth (issue key, correct fix) is
used only for scoring, never shown to the agents.
"""
from __future__ import annotations

import random

ISSUES = {
    "sso_loop": dict(area="sign-in", code="ERR_SAML_CLOCK_SKEW", doc="troubleshooting_auth.md", diag=3,
                     fix="Raise Admin > Security > SSO 'Allowed clock skew' to 300s and enable NTP on the IdP host."),
    "totp_rejected": dict(area="sign-in", code="", doc="troubleshooting_auth.md", diag=2,
                          fix="Run the authenticator's 'Time correction for codes' / enable automatic phone time; use recovery codes meanwhile."),
    "webhook_410": dict(area="integrations", code="HTTP 410", doc="troubleshooting_integrations.md", diag=3,
                        fix="Update the webhook URL, rotate the signing secret, update the receiver, then re-enable and replay failed deliveries."),
    "sf_sync_409": dict(area="integrations", code="ERR_SYNC_409", doc="troubleshooting_integrations.md", diag=4,
                        fix="Set the Salesforce field-mapping conflict policy to 'Last writer wins' and run 'Resync conflicts'."),
    "api_429": dict(area="api", code="HTTP 429", doc="troubleshooting_integrations.md", diag=2,
                    fix="Switch to /v2/bulk endpoints and honour Retry-After with exponential backoff."),
    "slack_channel": dict(area="integrations", code="channel_not_found", doc="troubleshooting_integrations.md", diag=2,
                          fix="Invite the bot to the private channel with /invite @Flowbase and re-run the step."),
    "csv_99": dict(area="data", code="", doc="troubleshooting_data_billing.md", diag=4,
                   fix="Re-save the file as CSV UTF-8 without BOM (or enable Legacy importer) and import again."),
    "dst_late": dict(area="scheduling", code="", doc="troubleshooting_data_billing.md", diag=3,
                     fix="Change the schedule's time zone from a fixed UTC offset to the IANA zone (e.g. America/Detroit)."),
    "email_spam": dict(area="email", code="", doc="troubleshooting_data_billing.md", diag=3,
                       fix="Add the two DKIM CNAME records from Settings > Email domains and wait for verification."),
    "vat_missing": dict(area="billing", code="", doc="troubleshooting_data_billing.md", diag=2,
                        fix="Add the VAT number to the billing entity in Billing > Tax settings and regenerate the invoices."),
    # not in the docs: a human solves these the first time
    "safari_blank": dict(area="dashboards", code="", doc=None, diag=5,
                         fix="Enable 'First-party embed domain' (dashboards.<your-domain>) so Safari ITP stops blocking the embed cookie."),
    "seat_limit": dict(area="billing", code="ERR_SEAT_LIMIT", doc=None, diag=5,
                       fix="Remove deactivated users from Billing > Seats; they keep counting until removed, not just deactivated."),
}

TICKETS = {
    "sso_loop": [
        ("SSO keeps looping back to login", "Since this morning nobody can log in through Okta. After the Okta screen we land on the Flowbase login page again, forever. The SSO debug page says ERR_SAML_CLOCK_SKEW.", "en"),
        ("Okta sign in redirect loop", "Our users get bounced between Okta and your login page. Error in the SSO debug view: ERR_SAML_CLOCK_SKEW. Started after our IdP server reboot.", "en"),
        ("Bucle de inicio de sesión con SSO", "Al iniciar sesión con SSO volvemos a la página de login una y otra vez. El depurador muestra ERR_SAML_CLOCK_SKEW.", "es"),
    ],
    "totp_rejected": [
        ("2FA codes always invalid", "My authenticator codes are rejected every time, even when I type them immediately. Two-factor login is impossible.", "en"),
        ("authenticator code not accepted", "Six digit code from Google Authenticator says invalid code on every try. I'm locked out of two-factor sign in.", "en"),
        ("Codes 2FA refusés", "Les codes de mon application d'authentification à deux facteurs sont toujours invalides (two-factor code invalid).", "fr"),
    ],
    "webhook_410": [
        ("Webhooks failing with 410", "All our webhook deliveries fail with HTTP 410 Gone and the webhook got disabled. We moved our API last week.", "en"),
        ("webhook disabled after errors", "Webhook log full of HTTP 410 responses, now the webhook is auto-disabled. Endpoint was migrated to a new host.", "en"),
        ("Webhook deshabilitado", "Las entregas del webhook fallan con HTTP 410 y se deshabilitó automáticamente.", "es"),
    ],
    "sf_sync_409": [
        ("Salesforce sync stopped", "Records stopped syncing to Salesforce. The sync log shows ERR_SYNC_409 on several contacts.", "en"),
        ("ERR_SYNC_409 on accounts", "Getting ERR_SYNC_409 conflicting update errors in the Salesforce integration, accounts not updating.", "en"),
        ("Conflit de synchronisation Salesforce", "La synchronisation Salesforce échoue avec ERR_SYNC_409 sur plusieurs comptes.", "fr"),
    ],
    "api_429": [
        ("API 429 during import job", "Our nightly job calling your API fails with HTTP 429 Too Many Requests after a few minutes.", "en"),
        ("Too many requests error", "Bulk update script gets HTTP 429 rate limit responses. How do we load 50k records?", "en"),
        ("Error 429 en la API", "Nuestro script recibe HTTP 429 Too Many Requests al cargar registros.", "es"),
    ],
    "slack_channel": [
        ("Slack step fails channel_not_found", "The 'post to Slack' action fails with channel_not_found but the channel definitely exists (it's private).", "en"),
        ("Slack post error", "Workflow can't post to our #deals-private channel, Slack returns channel_not_found.", "en"),
        ("Erreur Slack channel_not_found", "L'action Slack échoue avec channel_not_found sur un canal privé.", "fr"),
    ],
    "csv_99": [
        ("CSV import stuck at 99%", "Uploading a CSV of 3,000 contacts, it gets to 99% and just sits there. No error. Exported from Excel.", "en"),
        ("import never finishes", "Contact import hangs at 99 percent forever, file came from Excel Unicode text export.", "en"),
        ("Importación CSV atascada en 99%", "La importación del CSV se queda en 99% y no termina. El archivo viene de Excel.", "es"),
    ],
    "dst_late": [
        ("Scheduled runs an hour late", "Since the clocks changed on Sunday, our 9:00 scheduled workflow runs at 10:00.", "en"),
        ("schedule off by one hour after daylight saving", "Daily schedule now fires one hour late after daylight saving time ended.", "en"),
        ("Programación con una hora de retraso", "Desde el cambio de horario, el flujo programado se ejecuta una hora tarde (daylight saving).", "es"),
    ],
    "email_spam": [
        ("Workflow emails go to spam", "Emails our workflows send from @acme-mail.com land in Gmail spam folders.", "en"),
        ("emails flagged as spam", "Customers report our automated emails from our custom domain end up in spam.", "en"),
        ("Correos en spam", "Los correos de los flujos enviados desde nuestro dominio llegan a spam.", "es"),
    ],
    "vat_missing": [
        ("VAT number missing on invoice", "Our invoices don't show our VAT number, finance needs it for October and November.", "en"),
        ("invoice without VAT ID", "The invoice PDF has no VAT number even though we added it last week.", "en"),
        ("Numéro de TVA absent", "Notre numéro de TVA (VAT) n'apparaît pas sur la facture PDF.", "fr"),
    ],
    "safari_blank": [
        ("Dashboards blank in Safari", "Embedded dashboards show empty widgets in Safari only. Chrome is fine.", "en"),
        ("Safari shows empty charts", "Our team on Macs sees blank dashboard widgets in Safari; same dashboards work in Chrome.", "en"),
        ("Tableaux vides sous Safari", "Les widgets des tableaux de bord intégrés sont vides dans Safari (Chrome OK).", "fr"),
    ],
    "seat_limit": [
        ("Can't add user: ERR_SEAT_LIMIT", "Adding a new user fails with ERR_SEAT_LIMIT but we deactivated 3 people yesterday, so seats should be free.", "en"),
        ("seat limit reached error", "ERR_SEAT_LIMIT when inviting a teammate although we have deactivated users.", "en"),
        ("Error ERR_SEAT_LIMIT", "No podemos añadir usuarios: ERR_SEAT_LIMIT, aunque desactivamos cuentas.", "es"),
    ],
}

ONE_OFFS = [
    ("Feature request: dark mode", "Any plans for a dark theme in the editor?", "en", "feature_request"),
    ("GDPR data export", "Please send a full export of the personal data you hold on me.", "en", "privacy_request"),
    ("Change company name on account", "We rebranded from Acme Corp to Acmely. Can you update the workspace name?", "en", "account_admin"),
    ("Cancel subscription", "We'd like to cancel at the end of the current term.", "en", "billing_admin"),
]


def tickets(seed: int = 11) -> list[dict]:
    """First reports come first (in random order), repeats later, one-offs mixed in."""
    r = random.Random(seed)
    keys = list(TICKETS)
    r.shuffle(keys)
    firsts = [(k, 0) for k in keys]
    early = [(k, 1) for k in keys[:8]]  # some repeats arrive before the fix is approved
    r.shuffle(early)
    rest = [(k, i) for k in keys for i in (1, 2) if (k, i) not in early[:6]]
    r.shuffle(rest)
    order = firsts[:8] + early[:6] + firsts[8:] + rest
    out = []
    seen: dict[str, int] = {}
    for k, i in order:
        subj, body, lang = TICKETS[k][i]
        seen[k] = seen.get(k, 0) + 1  # occurrence = arrival order, not variant index
        out.append({"id": "", "subject": subj, "body": body, "lang": lang, "truth": k, "occurrence": seen[k]})
    for j, (subj, body, lang, cat) in enumerate(ONE_OFFS):
        pos = 6 + j * 9
        out.insert(min(pos, len(out)), {"id": "", "subject": subj, "body": body, "lang": lang,
                                        "truth": f"oneoff:{cat}", "occurrence": 1})
    for n, t in enumerate(out):
        t["id"] = f"T-{1001 + n}"
    return out
