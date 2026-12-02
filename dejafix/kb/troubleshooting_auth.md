# Flowbase troubleshooting: sign-in and security

## SSO login loop (SAML)
Symptom: after signing in at the identity provider, users are sent back to the Flowbase login page in a loop. The browser console or the SSO debug page shows ERR_SAML_CLOCK_SKEW.
Cause: the identity provider's clock and Flowbase's clock differ by more than the allowed assertion window (60 seconds by default).
Fix: in Admin > Security > SSO, raise "Allowed clock skew" to 300 seconds, then ask the IdP admin to enable NTP time sync on the IdP host.

## Two-factor codes rejected
Symptom: six-digit authenticator codes are always "invalid", even when typed quickly.
Cause: the phone's clock has drifted, so time-based codes are generated for the wrong 30-second window.
Fix: in the authenticator app, run "Time correction for codes" (Google Authenticator: Settings > Time correction) or enable automatic date and time on the phone. Recovery codes still work while fixing the clock.
