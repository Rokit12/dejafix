"""Held-out relevance probes: each asked as the agents ask today (keywords) and as a plain question.
They are never used to choose fixes in the self-learning loop (mekokit/learning.py)."""
from mekokit.learning import Probe

DP = "dejafix-knowledge"
# datapacks whose real agent searches the self-learning loop works through
LEARN_DPS = ['dejafix-knowledge', 'dejafix-tickets']
PROBES = [
    Probe('Our webhook got disabled because every delivery returns 410 Gone. How do we fix it?', 'Webhooks failing with 410 HTTP 410 integrations', DP, '410'),
    Probe('Records stopped syncing to Salesforce with ERR_SYNC_409. What should we change?', 'Salesforce sync stopped ERR_SYNC_409 integrations', DP, 'ERR_SYNC_409|conflict'),
    Probe("Our bulk import job hits HTTP 429 Too Many Requests. What's the limit and fix?", 'API 429 during import job HTTP 429 api', DP, '429|bulk'),
    Probe('Posting to a private Slack channel fails with channel_not_found. Why?', 'Slack step fails channel_not_found integrations', DP, 'channel_not_found'),
    Probe("Users are stuck in an Okta SSO login loop. What's wrong?", 'SSO keeps looping back to login sign-in', DP, 'SSO|SAML|loop'),
    Probe('Our CSV import of contacts freezes at 99%. How do we get past it?', 'CSV import stuck at 99% data', DP, '99%|CSV'),
    Probe('Emails our workflows send from our domain land in spam. How do we stop that?', 'emails flagged as spam email', DP, 'spam|SPF|DKIM|Verify'),
    Probe("We can't add a user because of ERR_SEAT_LIMIT after deactivating people. Why?", "Can't add user ERR_SEAT_LIMIT billing", DP, 'ERR_SEAT_LIMIT|seat'),
]
