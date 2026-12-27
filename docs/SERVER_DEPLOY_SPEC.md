# Figures Private Pack Server Deploy Spec

This document describes how to host companion `.companionpack.zip` archives (and the optional `room_decor_bundle.companionpack.zip`) on a personal static HTTPS server so clean **Figures** installs can fetch and verify packs with SHA-256 checksums.

> Keep all API keys, Bearer tokens, and personal paths strictly outside git and `index.json`.

## 1. Bundle Directory Layout

Generate the server directory from a full Figures checkout:

```bash
python3 scripts/package_for_release.py \
  --pack-server dist/pack_server \
  --base-url https://packs.example.com/figures-packs
```

Generated output:

```text
dist/pack_server/
  index.json                           # Catalog with pack_id, version, url, sha256, size_bytes
  room_decor_bundle.companionpack.zip  # Optional shared furniture props & wallpapers
  gimp.companionpack.zip
  firefox.companionpack.zip
  godot.companionpack.zip
  libtas.companionpack.zip
  blender.companionpack.zip
  bundle_*.companionpack.zip
  SERVER_SYNC.md
  README_SERVER.txt
```

## 2. `index.json` Schema

Each entry under `"packs"` provides:

- `id` (string): unique lowercase identifier
- `name` / `description` / `version` / `author`
- `companions` (list of string): companion IDs included in the archive
- `filename` (string): archive filename (e.g. `gimp.companionpack.zip`)
- `url` (string): full or relative download URL to the `.companionpack.zip`
- `sha256` (string): lowercase hex SHA-256 verified by Figures before extracting
- `size_bytes` (int): archive byte size

## 3. Static HTTPS Serving Snippets

### Caddy

```caddyfile
packs.example.com {
    handle_path /figures-packs/* {
        root * /srv/www/figures-packs
        file_server
    }
}
```

Optional Bearer-token gate (match `FIGURES_PACK_SERVER_TOKEN` / `companion_pack_server_token`):

```caddyfile
packs.example.com {
    handle_path /figures-packs/* {
        @unauth not header Authorization "Bearer {$FIGURES_PACK_SERVER_TOKEN}"
        respond @unauth "Unauthorized" 401
        root * /srv/www/figures-packs
        file_server
    }
}
```

### Nginx

```nginx
location /figures-packs/ {
    alias /srv/www/figures-packs/;
    autoindex off;
    add_header Cache-Control "public, max-age=300";
}
```

Optional Bearer-token gate:

```nginx
map $http_authorization $figures_auth_ok {
    default 0;
    "Bearer REPLACE_WITH_SERVER_TOKEN" 1;
}

server {
    location /figures-packs/ {
        if ($figures_auth_ok = 0) { return 401; }
        alias /srv/www/figures-packs/;
        autoindex off;
    }
}
```

## 4. Sync Flow (Dev Machine -> Server Root)

### Same Machine or SSH `rsync`

```bash
rsync -av --delete dist/pack_server/ /srv/www/figures-packs/
```

### Optional Periodic Systemd Timer (Pull/Sync)

Create `~/.config/systemd/user/figures-packs-sync.service`:

```ini
[Unit]
Description=Sync Figures pack bundle to static web root

[Service]
Type=oneshot
ExecStart=/usr/bin/rsync -av --delete /path/to/dist/pack_server/ /srv/www/figures-packs/
```

Create `~/.config/systemd/user/figures-packs-sync.timer`:

```ini
[Unit]
Description=Periodic sync of Figures pack server bundle

[Timer]
OnBootSec=2min
OnUnitActiveSec=6h

[Install]
WantedBy=timers.target
```

Enable with:

```bash
systemctl --user enable --now figures-packs-sync.timer
```

## 5. Client-Side Figures Setup

In `~/.config/ai_gimp_addons/config.json` (or via **Companion Forge & Packs -> Install / Server**):

```json
{
  "companion_pack_server_url": "https://packs.example.com/figures-packs/index.json",
  "companion_pack_server_token": ""
}
```

Leave `companion_pack_server_token` empty for private-LAN/VPN servers without auth, or set `FIGURES_PACK_SERVER_TOKEN` in the shell environment instead of writing tokens to disk.
