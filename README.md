# iCloud Mail MCP

An MCP server that lets Claude **read, search, write and send** email from your iCloud address (`@icloud.com`, `@me.com`, `@mac.com` or an iCloud+ custom domain), with a **saved signature appended automatically** to every email you send.

- Reading over IMAP: `imap.mail.me.com:993` (SSL)
- Sending over SMTP: `smtp.mail.me.com:587` (STARTTLS)
- Authentication with an Apple **app-specific password** (never your main Apple Account password)

## Available tools

| Tool | What it does |
|---|---|
| `list_mailboxes` | Lists folders with message and unread counts |
| `list_emails` | Latest emails in a folder (optionally unread only) |
| `search_emails` | Search by text, sender, recipient, subject, dates |
| `read_email` | Reads a full email (body + list of attachments) |
| `download_attachment` | Saves an attachment to disk |
| `mark_email` | Read / unread, flagged / unflagged |
| `move_email` / `delete_email` | Moves an email, or moves it to the trash |
| `send_email` | Sends an email (plain text or HTML, CC, BCC, attachments) |
| `reply_email` | Replies (or replies all) in the same thread, quoting the original |
| `save_draft` | Saves a draft to the iCloud Drafts folder |
| `set_signature` / `get_signature` / `delete_signature` | Manage your signature |

### Signature

Just tell Claude: *"Save my signature: Best regards, Jo – +33 6 12 34 56 78"*. It is stored locally in `~/.config/icloud-mail-mcp/signature.txt` (override with `ICLOUD_SIGNATURE_FILE`) and appended automatically to every email sent with `send_email`, `reply_email` and `save_draft`. To send one email without it, ask for that: the tools take `include_signature=false`. In replies, the signature goes below your text and above the quoted message.

## 1. Create an app-specific password

1. Go to <https://account.apple.com> and sign in (two-factor authentication must be on).
2. **Sign-In and Security** → **App-Specific Passwords** → **Generate an app-specific password**.
3. Give it a name (e.g. "Claude MCP") and copy the `xxxx-xxxx-xxxx-xxxx` password.

You can revoke it at any time from the same page.

## 2. Install

Requires Python 3.10 or later.

```bash
git clone https://github.com/Humira40mg/icloud-mail-mcp.git
cd icloud-mail-mcp
python3 -m venv .venv
.venv/bin/pip install .
```

The server is installed at `.venv/bin/icloud-mail-mcp` (on Windows: `.venv\Scripts\icloud-mail-mcp.exe`). Note the **absolute path** to this file, for example `/Users/jo/icloud-mail-mcp/.venv/bin/icloud-mail-mcp`.

With [uv](https://docs.astral.sh/uv/) you can instead run `uv tool install .` and use the `icloud-mail-mcp` command.

## 3. Environment variables

| Variable | Required | Description |
|---|---|---|
| `ICLOUD_EMAIL` | yes | Your iCloud email address |
| `ICLOUD_APP_PASSWORD` | yes | The app-specific password |
| `ICLOUD_DISPLAY_NAME` | no | Name shown in the "From" field |
| `ICLOUD_SAVE_TO_SENT` | no | Defaults to `true`: iCloud does not store emails sent over SMTP, so the server copies each sent email into "Sent Messages". Set it to `false` if you ever get duplicates |
| `ICLOUD_SIGNATURE_FILE` | no | Location of the signature file |

Never commit these values: `.env` is ignored by `.gitignore`, and `.env.example` is a template.

## 4. Configure Claude Desktop

Open **Settings → Developer → Edit Config**, which opens `claude_desktop_config.json`:

- macOS: `~/Library/Application Support/Claude/claude_desktop_config.json`
- Windows: `%APPDATA%\Claude\claude_desktop_config.json`

Add:

```json
{
  "mcpServers": {
    "icloud-mail": {
      "command": "/Users/jo/icloud-mail-mcp/.venv/bin/icloud-mail-mcp",
      "env": {
        "ICLOUD_EMAIL": "first.last@icloud.com",
        "ICLOUD_APP_PASSWORD": "xxxx-xxxx-xxxx-xxxx",
        "ICLOUD_DISPLAY_NAME": "First Last"
      }
    }
  }
}
```

Restart Claude Desktop. The tools show up in the connectors menu.

## 5. Configure Claude Code

```bash
claude mcp add icloud-mail --scope user \
  -e ICLOUD_EMAIL=first.last@icloud.com \
  -e ICLOUD_APP_PASSWORD=xxxx-xxxx-xxxx-xxxx \
  -e ICLOUD_DISPLAY_NAME="First Last" \
  -- /Users/jo/icloud-mail-mcp/.venv/bin/icloud-mail-mcp
```

Check with `claude mcp list`, or `/mcp` inside a session.

## Example prompts

- "Show me my 10 latest unread emails."
- "Find emails from the bank since November 1st."
- "Read Paul's email and draft a reply."
- "Email marie@example.com to move the meeting to Thursday."
- "Save my signature: Kind regards, Jo."

Claude is instructed to show you the draft before sending anything.

## Known limitations

- `search_emails` only accepts ASCII search terms (a limitation of iCloud IMAP search with Python's standard library). Search for "reunion" rather than "réunion".
- iCloud folders are named `INBOX`, `Sent Messages`, `Drafts`, `Deleted Messages`, `Junk` and `Archive`. `list_mailboxes` gives the exact list.
- The password is stored in plain text in Claude's config file on your computer. Revoke it on account.apple.com if needed.

## Troubleshooting

- **"IMAP/SMTP login refused"**: you are probably using your Apple Account password instead of an app-specific password, or the address is wrong.
- **The server doesn't show up**: make sure the `command` path is absolute and exists, then check the logs (Claude Desktop on macOS: `~/Library/Logs/Claude/mcp-server-icloud-mail.log`).
- **Manual test**: `npx @modelcontextprotocol/inspector /path/to/.venv/bin/icloud-mail-mcp`
