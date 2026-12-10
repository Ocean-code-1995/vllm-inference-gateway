---
name: react-ui
description: Build and verify the single-screen React model test chat, including tab memory, context accounting and streamed rendering.
---

# React UI

Keep the session key, draft, attachments and transcript in tab memory. A new chat invalidates pending work. Guard late token counts and streamed updates so they cannot overwrite a newer draft or turn. Use the engine’s count for the exact pending request and label unavailable counts explicitly.

Keep message rendering separate from transport. Render model text through safe Markdown components, preserve code whitespace for copying, and treat model-supplied links and images as untrusted. Exercise Send, Stop, context warnings and clipboard behavior through visible controls with `npm --prefix ui test`.
