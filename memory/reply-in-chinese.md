---
name: reply-in-chinese
description: "User wants every reply in Chinese (Traditional, as they write)"
metadata:
  node_type: memory
  type: feedback
  originSessionId: edd67f9a-14aa-44f1-a8a7-d31059e9acda
  modified: 2026-11-28T14:34:15.345Z
---

Reply to the user in Chinese, Traditional characters (they write Traditional, e.g. 任務組、傳遞).

**Why:** 2026-11-24 they said 「接下來對話都中文」 after one English reply.
2026-11-28 they had to repeat it (「接下來都説中文」) after a reply in English — this holds even after a context summary or a long English tool-output stretch.
**How to apply:** all user-facing text (messages, wrap-up recaps, questions, README for them) in Traditional Chinese; code comments and identifiers may stay English.
