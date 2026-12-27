#Overview

PBBot is the club's WhatsApp bot. It manages events and tasks, send remainders, helps the team and posts alerts.

## Bird's eye view 

The bot takes a whatsapp message, decides which features it is for, checks the permission, reads or writes the data accordingly and replies.

```mermaid
flowchart LR
    WA[WhatsApp] <--> BOT[bot.py]
    BOT --> REG[registry.py]
    REG --> NL[natural_language.py]
    NL <--> LLM[Mistral AI]
    NL --> FEAT[features/]
    REG --> FEAT
    FEAT <--> PG[(PostgreSQL)]
    MONGO[(MongoDB)] -->|read only| STATS[registration_stats.py]
    STATS --- FEAT
```
**Built with:** Python, Neonize, PostgreSQL, Mistral (plain-english requests) and MongoDB (registration stats).

## Life of a message 

1. `on_message` in `bot.py` filters out the bot's own messages, old messages.
2. The message joins a queue
3. `_dispatch_worker` takes one message at a time and calls `dispatch` in `features/registry.py`.
4. `dispatch` routes the message:
   - **First:** natural language, then work commands. If either handles
     the message, routing stops.
   - **Otherwise:** it goes to the other features (admin, help, media,
     cards, tagging, subgroups, reminders, reports, labels, SIH and
     registration stats), and each ignores what isn't relevant to it.
5. The matching feature checks permission with `gate`.
6. It reads or write the database accordingly and then replies with `client.send_message`.

## WhatsApp IDs: 

A **JID** is WhatsApp's address for a person written as `user@server`. The part after @ shows the type of ID (JID, LID , Group JID).

| Type | Example | Identifies |
|---|---|---|
| Phone JID | `918745676996@s.whatsapp.net` | A person, by phone number |
| LID | `123456789012345@lid` | A person, by a private ID |
| Group JID | `120363012345678901@g.us` | A group |

A person may appear under a phone JID or LID, so the bot links the two. This way it keeps the assignment together.


## Code map

### `bot.py`
Entry point. `main` connects the database and WhatsApp , registers features and starts required background jobs.

**Roles**
 
- **Everyone:** anyone in the group
- **Member:** active users (new senders are added automatically)
- **Admin:** users with the admin role
 
| Feature | File (`features/`) | Example | Access |
|---|---|---|---|
| Work: events, tasks, progress | `work.py` | `!my` `!assign` | Members |
| Reminders | `reminders.py` | `!reminders` | Members; changes by admins |
| Reports and audit | `reports.py` | `!audit` `!report`| Admins |
| Users and roles | `admin.py` | `!admins` | Members list admins; admins manage users |
| Labels | `labels.py` | `!labels` | Members manage themselves; admins manage others |
| Subgroups | `subgroups.py` | `@blog-team` | Members tag; admins manage |
| Community tagging | `community_tag.py` | `@group-name` | Everyone |
| Media tasks | `media.py` | `!todo` | Media group |
| Cards | `cards.py` | `!card` | Media group |
| SIH watcher | `sih.py` | `!sih` | Members |
| Registration stats | `registration_stats.py` | `!reg-stats` | Members |
| Help | `help.py` | `!help` | Everyone |

**Natural language:** `natural_language.py` handles messages that mention the bot. The model interprets the request; the bot's own code checks permission and acts.


## File structure
 
```
whatsapp-bot/
├── bot.py                 # entry point
├── list_groups.py         # lists group IDs
├── features/
│   ├── registry.py        # routes messages
│   ├── work.py, admin.py, ...   # features (see table above)
│   ├── natural_language.py
│   ├── nl_*.py, agent_runtime.py  # natural-language support
│   ├── neonize_policy.py  # limitation of bots
│   └── text.py             user-written text
├── db/
│   ├── database.py        # database connection
│   ├── models.py          # tables
│   ├── auth.py            # users and permissions
│   ├── *_store.py         # reads and writes data
│   └── seed_admin.py      # creates the first admin
├── migrations/            # schema changes
├── cards/                 # card resources
├── tests/                 # automated tests
└── .github/workflows/     # deployment and server checks
```

PostgreSQL stores users, work, reminders, media posts, labels and audit logs. MongoDB is only read for registration statistics.

## Rules to remember

- Messages are handled one at a time.
- Old messages are ignored after a reconnect.
- The bot's sending is restricted by `neonize_policy.py`.

## Getting started
 
[Setup and usage](../README.md) · [Deployment](deployment.md)