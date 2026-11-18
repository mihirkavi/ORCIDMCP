# Agent guide: orcid-mcp

- Never read, print, log or commit the ORCID client secret or access token. They live only in the macOS Keychain (services `orcid-client-secret`, `orcid-read-public-token`) or env vars. Users set them with `scripts/orcid-setup-credentials`; never ask for the secret in chat.
- Public API only, read-only. Don't add write endpoints without Member API credentials and an explicit owner-consent flow.
- Confirm an ORCID iD with the user before writing it into any metadata; names are ambiguous.
- Tests use fake data or ORCID's public test record (Josiah Carberry, 0000-0002-1825-0097) only.
- Run the offline tests before committing: `uv run --with mcp==2.3.0 python -m unittest discover -s tests`.
- Layout: `server/orcid_client.py` (HTTP, OAuth, Keychain, shaping), `server/orcid_mcp.py` (tools), `scripts/orcid-setup-credentials`.
