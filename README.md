# MCP iCloud Mail

Serveur MCP qui permet à Claude de **lire, rechercher, écrire et envoyer** des mails depuis votre adresse iCloud (`@icloud.com`, `@me.com`, `@mac.com` ou domaine personnalisé iCloud+), avec une **signature enregistrée ajoutée automatiquement** à la fin de chaque mail envoyé.

- Lecture via IMAP : `imap.mail.me.com:993` (SSL)
- Envoi via SMTP : `smtp.mail.me.com:587` (STARTTLS)
- Authentification par **mot de passe spécifique à l'app** Apple (jamais votre mot de passe Apple principal)

## Outils disponibles

| Outil | Rôle |
|---|---|
| `list_mailboxes` | Liste les dossiers avec le nombre de mails et de non lus |
| `list_emails` | Derniers mails d'un dossier (option : non lus seulement) |
| `search_emails` | Recherche par texte, expéditeur, destinataire, sujet, dates |
| `read_email` | Lit un mail complet (corps + liste des pièces jointes) |
| `download_attachment` | Enregistre une pièce jointe sur le disque |
| `mark_email` | Lu / non lu, drapeau |
| `move_email` / `delete_email` | Déplace un mail, ou le met à la corbeille |
| `send_email` | Envoie un mail (texte ou HTML, CC, CCI, pièces jointes) |
| `reply_email` | Répond (ou répond à tous) dans le même fil, en citant l'original |
| `save_draft` | Enregistre un brouillon dans le dossier Drafts d'iCloud |
| `set_signature` / `get_signature` / `delete_signature` | Gère la signature |

### La signature

Dites simplement à Claude : *« Enregistre ma signature : Cordialement, Jo – 06 12 34 56 78 »*. Elle est stockée localement dans `~/.config/icloud-mail-mcp/signature.txt` (modifiable avec `ICLOUD_SIGNATURE_FILE`) et ajoutée automatiquement à la fin de chaque mail envoyé avec `send_email`, `reply_email` et `save_draft`. Pour un mail sans signature, demandez-le : l'outil a l'option `include_signature=false`. Pour une réponse, la signature se place sous votre texte et au-dessus du message cité.

## 1. Créer un mot de passe spécifique à l'app

1. Allez sur <https://account.apple.com> et connectez-vous (l'identification à deux facteurs doit être activée).
2. **Connexion et sécurité** → **Mots de passe pour app** → **Générer un mot de passe**.
3. Donnez-lui un nom (ex. « Claude MCP ») et copiez le mot de passe `xxxx-xxxx-xxxx-xxxx`.

Vous pourrez le révoquer à tout moment depuis la même page.

## 2. Installer

Python 3.10 ou plus est requis.

```bash
cd mcp-icloud-mail
python3 -m venv .venv
.venv/bin/pip install .
```

Le serveur s'installe dans `.venv/bin/icloud-mail-mcp` (sous Windows : `.venv\Scripts\icloud-mail-mcp.exe`). Notez le **chemin absolu** de ce fichier, par exemple `/Users/jo/mcp-icloud-mail/.venv/bin/icloud-mail-mcp`.

Avec [uv](https://docs.astral.sh/uv/), vous pouvez aussi faire `uv tool install .` puis utiliser la commande `icloud-mail-mcp`.

## 3. Variables d'environnement

| Variable | Obligatoire | Description |
|---|---|---|
| `ICLOUD_EMAIL` | oui | Votre adresse iCloud |
| `ICLOUD_APP_PASSWORD` | oui | Le mot de passe spécifique à l'app |
| `ICLOUD_DISPLAY_NAME` | non | Nom affiché dans le champ « De » |
| `ICLOUD_SAVE_TO_SENT` | non | `true` pour copier chaque mail envoyé dans « Sent Messages » (à activer seulement si vos envois n'y apparaissent pas déjà, sinon vous aurez des doublons) |
| `ICLOUD_SIGNATURE_FILE` | non | Emplacement du fichier de signature |

Ne mettez jamais ces valeurs dans un dépôt Git : le fichier `.env` est ignoré par `.gitignore`, et `.env.example` sert de modèle.

## 4. Configurer Claude Desktop

Ouvrez **Réglages → Développeur → Modifier la config**, ce qui ouvre `claude_desktop_config.json` :

- macOS : `~/Library/Application Support/Claude/claude_desktop_config.json`
- Windows : `%APPDATA%\Claude\claude_desktop_config.json`

Ajoutez :

```json
{
  "mcpServers": {
    "icloud-mail": {
      "command": "/Users/jo/mcp-icloud-mail/.venv/bin/icloud-mail-mcp",
      "env": {
        "ICLOUD_EMAIL": "prenom.nom@icloud.com",
        "ICLOUD_APP_PASSWORD": "xxxx-xxxx-xxxx-xxxx",
        "ICLOUD_DISPLAY_NAME": "Prénom Nom"
      }
    }
  }
}
```

Redémarrez Claude Desktop. Les outils apparaissent dans le menu des connecteurs.

## 5. Configurer Claude Code

```bash
claude mcp add icloud-mail --scope user \
  -e ICLOUD_EMAIL=prenom.nom@icloud.com \
  -e ICLOUD_APP_PASSWORD=xxxx-xxxx-xxxx-xxxx \
  -e ICLOUD_DISPLAY_NAME="Prénom Nom" \
  -- /Users/jo/mcp-icloud-mail/.venv/bin/icloud-mail-mcp
```

Vérifiez avec `claude mcp list`, ou `/mcp` dans une session.

## Exemples de demandes

- « Montre-moi mes 10 derniers mails non lus. »
- « Cherche les mails de la banque depuis le 1er novembre. »
- « Lis le mail de Paul et propose une réponse. »
- « Envoie à marie@exemple.fr un mail pour décaler la réunion à jeudi. »
- « Enregistre ma signature : Bien à vous, Jo. »

Claude est invité à vous montrer le brouillon avant tout envoi.

## Limites connues

- La recherche (`search_emails`) n'accepte que des termes sans accents (limite de la recherche IMAP d'iCloud avec la bibliothèque standard Python). Cherchez « reunion » plutôt que « réunion ».
- Les dossiers iCloud s'appellent `INBOX`, `Sent Messages`, `Drafts`, `Deleted Messages`, `Junk` et `Archive`. `list_mailboxes` donne la liste exacte.
- Le mot de passe est stocké en clair dans le fichier de configuration de Claude, sur votre ordinateur. Révoquez-le sur account.apple.com si besoin.

## Dépannage

- **« Connexion IMAP/SMTP refusée »** : vous utilisez probablement votre mot de passe Apple au lieu d'un mot de passe spécifique à l'app, ou l'adresse est incorrecte.
- **Le serveur n'apparaît pas** : vérifiez que le chemin dans `command` est absolu et existe, puis consultez les logs (Claude Desktop : `~/Library/Logs/Claude/mcp-server-icloud-mail.log`).
- **Test manuel** : `npx @modelcontextprotocol/inspector /chemin/vers/.venv/bin/icloud-mail-mcp`
