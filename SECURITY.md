# Security

This release is a local single-user application without authentication or tenant isolation. Bind UI/API to loopback and do not expose the service directly to the internet. Documents and model responses are untrusted data.

Never commit .env, private database connections, raw user databases or API keys. For an ordinary issue use GitHub Issues; for a vulnerability use the repository's private vulnerability reporting channel if enabled. Do not post active secrets publicly. If a key is exposed, revoke it with its provider; deleting a file does not revoke a key.

## Sharing a demo

Use a separate workspace with synthetic documents. Check every frame for account names, local paths, chats and connection settings. Review the media itself before sharing it. Automated text checks cannot inspect pixels.
