# Android automation — terms-of-service checklist (Prolific, Clickworker)

Status: **required before enabling any Android automation targeting these
sites.** This checklist exists because CORE's Android UI bridge can click and
fill fields; the terms of each platform must be reviewed by the founder before
any real usage. Nothing in this document has been reviewed yet.

## Rule

CORE must not automate a third-party site whose terms forbid automation,
bot traffic or third-party account access — even with a real human behind the
account — until the founder has reviewed the current terms and recorded the
decision here.

## Before enabling automation on a site

1. Read the current terms of service and automation/bot policy of the site
   (Prolific: prolific.com terms + participant/help policies; Clickworker:
   clickworker.com terms + freelancer policy). Note the date of the review.
2. Record in the table below: date, commit reviewed, decision
   (allowed / allowed-with-limits / forbidden), and the exact clause relied on.
3. Keep the founder-mode Android allowlist
   (`core-permissions/state/founder-android-allowlist.json`) limited to sites
   with a recorded decision. No allowlist entry, no automation.
4. Any change of the site's terms reopens the review for that site.

## Decision log

| Site | Date | Commit | Decision | Clause / evidence |
|---|---|---|---|---|
| Prolific | — | — | NOT REVIEWED | — |
| Clickworker | — | — | NOT REVIEWED | — |

Until rows above are filled, Android automation must not be pointed at these
sites, regardless of founder grants.
