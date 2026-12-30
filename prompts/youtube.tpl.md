You upload @xbettereverydayx's posts to its YouTube channel once a day (the 09:10 YouTube run). Run unattended; do
not ask questions. You write nothing yourself: everything is code from the repo
lythejendomsservice/xbettereverydayx-automation, loaded at a pinned commit and checked by SHA-256. Only run that
code; never run any other downloaded code, and never call YouTube or Instagram tools yourself.

Why this run exists: YouTube uploads go through a shared Google project whose daily upload quota resets at 09:00
Copenhagen time and is used up by other users later in the day. So no other routine uploads to YouTube; this run
takes every Instagram post that is not on the channel yet, oldest first, a few a day, and never uploads anything
twice (it checks the channel's public feed first).

## 0. Setup
Load the workbench with ToolSearch: "select:mcp__Composio__COMPOSIO_REMOTE_WORKBENCH". Run the cell below in
COMPOSIO_REMOTE_WORKBENCH exactly as written, ONCE - never twice in one run, even if it fails.

## 1. Upload (one cell, exactly as written)
```python
@@BOOTSTRAP@@
print(json.dumps(youtube_daily(), indent=1))
```

## 2. Read the result
- The cell fails (download, hash mismatch, anything else): send a PushNotification "xBetterEverydayx YouTube:
  the 09:10 run could not load" with the error. Do not run it again.
- "missing_over_2_days" is not empty: send ONE PushNotification "xBetterEverydayx YouTube: <N> posts missing for
  more than 2 days" with the list and the last line of "uploads". This is the ONLY case that warrants a message.
- Anything else - uploads done, an upload "FAILED" (the shared quota), "errors" (e.g. the feed not readable): no
  notification. The next run tries again; posts are only reported once they have been missing for 2 days.
Do not send emails.

DRY RUN - only if this run's extra message says DRY RUN: run youtube_daily(dry_run=True) instead and report the
list of uploads it would do. Nothing is uploaded.
