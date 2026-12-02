# Flowbase troubleshooting: integrations

## Webhook deliveries failing with 410 Gone
Symptom: the webhook log shows HTTP 410 for every delivery and the webhook is auto-disabled after 50 failures.
Cause: the receiving endpoint was removed or moved. Flowbase does not follow redirects for webhooks.
Fix: Settings > Webhooks > Edit, update the URL to the new endpoint, click "Rotate signing secret", update the secret in the receiver, then "Re-enable and replay failed".

## Salesforce sync conflict ERR_SYNC_409
Symptom: records stop syncing and the sync log shows ERR_SYNC_409 (conflicting update).
Cause: the same field was changed in Salesforce and Flowbase between sync runs, and the mapping is set to "manual resolution".
Fix: Integrations > Salesforce > Field mapping, set conflict policy to "Last writer wins" for the affected fields, then run "Resync conflicts".

## API rate limit (429)
Symptom: API calls fail with HTTP 429 Too Many Requests during bulk jobs.
Cause: the per-workspace limit is 600 requests per minute.
Fix: use the /v2/bulk endpoints (up to 500 records per call) and honour the Retry-After header with exponential backoff.

## Slack error channel_not_found
Symptom: Slack actions fail with channel_not_found even though the channel exists.
Cause: the channel is private and the Flowbase bot has not been invited.
Fix: in the Slack channel run /invite @Flowbase, then re-run the failed step.
