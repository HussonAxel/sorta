# Architecture technique Blood (`anomalyco/blood` v0.0.28) — Sorta

Ce document consigne l'analyse terrain effectuée sur le checkout de référence `anomalyco/blood` (`v0.0.28`) : architecture `workspace.blood`, preuve statique zéro-`.Net` par capacités (`caps` / `Grant`), disponibilité réelle des packages Blood, analyse critique de `pkg/ui`, pièges du compilateur pre-alpha, plan de durcissement Linux et stratégie de vérification formelle.

---

## 1. Découpage workspace & preuve statique zéro-`.Net`

### 1.1 Règles structurantes du système de packages Blood (`docs/guide/packages.md`)
1. **Toujours déclarer `caps: [...]` explicitement sur chaque membre local** : omettre `caps` dans un `package.blood` local octroie **toutes** les capacités localement, même si le consommateur restreint `Dep { caps: [] }`.
2. **Centraliser les `grants` transitifs dans `workspace.blood`** : un seul `Grant` par package cible, fusionnant `caps`, `allow_ffi` et `allow_callbacks`.
3. **Membres exécutables feuilles** : un membre présent dans `deps` d'un autre membre ne peut pas faire `provide { std.sys.Host }` dans son `main` ni déclarer `needs` dans un `main` binaire (sauf à `.` ou préfixe d'`entry`). `sorta_cli` et `sorta_app` sont donc des membres feuilles.
4. **Isolation hermétique des parseurs (`SECURITY.md`)** : `caps: []` interdit de `provide` un service hôte, mais n'empêche pas un appelant de passer un service via `needs { ... }`. Toutes les API publiques de `sorta_words` et `sorta_parsers` doivent donc avoir **zéro clause `needs`** (fonctions pures sur `[u8]` / `str`).
5. **Confinement FFI** : `allow_ffi: true` n'est pas une sandbox (le code C/Obj-C hérite des droits du processus). Tout FFI est isolé dans `sorta_os` (et les couches natives `pkg/ui*` de `sorta_app`).

### 1.2 Arborescence cible et manifestes types

```text
sorta/
├── workspace.blood          # toolchain: "0.0.28", members, grants centralisés (zéro .Net)
├── package.lock             # verrouillage déterministe des dépendances .Blood
├── sorta_words/             # caps: [], zéro FFI, zéro needs — Unicode, NLP 8 langues, chips
├── sorta_parsers/           # caps: [], zéro FFI, zéro needs — YAML R/W, HTML, OOXML/ODT/EPUB, PDF /Info, EXIF, Audio, GeoNames
├── sorta_core/              # caps: [.Clock, .Fs, .Random, .Stdio], zéro FFI — règles, compile, doublons, liés, bsqlite, Undo/Rewind
├── sorta_os/                # caps: [.Clock, .Env, .Fs, .Process], FFI confiné — watch, walk, rename_noreplace, xattr, Trash, OCR, convert, shims OS
├── sorta_cli/               # caps: [.Clock, .Env, .Fs, .Process, .Random, .Scheduler, .Stdio, .Tty] — CLI + TUI (pkg/tui)
└── sorta_app/               # caps: [.Clock, .Env, .Fs, .Process, .Random, .Scheduler, .Stdio] — GUI native (pkg/ui + ui.app + ui.desktop)
```

Exemple de `workspace.blood` (zéro `.Net` dans tout l'arbre) :
```blood
Workspace {
    toolchain: "0.0.28"
    members: [
        "sorta_words"
        "sorta_parsers"
        "sorta_core"
        "sorta_os"
        "sorta_cli"
        "sorta_app"
    ]
    grants: [
        Grant { via: ["sql.sqlite", "bsqlite"], source: .Blood, caps: [.Clock, .Fs, .Random, .Stdio] }
        Grant { via: ["watch", "walk"], source: .Blood, caps: [.Env, .Fs], allow_ffi: true }
        Grant { via: ["walk", "git.config"], source: .Blood, caps: [] }
        Grant { via: ["tui", "terminal"], source: .Blood, caps: [.Env], allow_ffi: true }
    ]
}
```

### 1.3 Matrice complète des capacités (`caps` / `Dep` / `Grant`)

Audit effectué sur tous les `pkg/*/package.blood` concernés dans `blood-ref/` : **aucune dépendance retenue ne requiert `.Net`**.

| Membre Sorta | `caps` | `test_caps` | `ffi` / `allow_ffi` | Dépendances directes (`Dep`) | Preuve sécurité |
|---|---|---|---|---|---|
| **`sorta_words`** | `[]` | `[]` | Aucun | `regex` (`[]`), `fuzzy` (`[]`) | Pur, zéro I/O, zéro FFI |
| **`sorta_parsers`** | `[]` | `[.Fs]` (fixtures) | Aucun | `yaml`, `zip`, `xml`, `html`, `pdf`, `image`, `semver` (tous `[]`), `sorta_words` | Parse fichiers hostiles en pur Blood sans I/O ni FFI |
| **`sorta_core`** | `[.Clock, .Fs, .Random, .Stdio]` | `[.Clock, .Env, .Fs, .Random, .Scheduler, .Stdio]` | Aucun (`false`) | `sorta_parsers`, `sorta_words`, `sql` (`[.Clock]`), `sql.sqlite` (`[.Clock, .Fs, .Random, .Stdio]`), `time` (`[.Fs]`) ; `test_deps`: `verify` | Zéro `.Net`, zéro `.Process`, zéro FFI |
| **`sorta_os`** | `[.Clock, .Env, .Fs, .Process]` | `[.Clock, .Env, .Fs, .Process, .Scheduler]` | FFI local + `allow_ffi: true` (`watch`, `walk`, `objc`) | `watch` (`[.Clock, .Env, .Fs]`), `walk` (`[.Env, .Fs]`), `objc` (`[]`, macOS) | Seul membre FFI / sous-processus (`tesseract`, `pdftotext`, `--run` allowlisté) ; zéro `.Net` |
| **`sorta_cli`** | `[.Clock, .Env, .Fs, .Process, .Random, .Scheduler, .Stdio, .Tty]` | idem | Via `sorta_os` + `tui` | `sorta_core`, `sorta_os`, `tui` (`[.Env]`, `allow_ffi: true`), `log` | Zéro `.Net` |
| **`sorta_app`** | `[.Clock, .Env, .Fs, .Process, .Random, .Scheduler, .Stdio]` | idem | `allow_ffi: true`, `allow_callbacks: ["blood_ui_live_relayout_cb"]` | `sorta_core`, `sorta_os`, `ui`, `ui.app`, `ui.desktop`, `motion` (tous `caps: []`) | Zéro `.Net`, zéro auto-update |

---

## 2. Matrice de disponibilité des briques Blood v0.0.28

| Besoin Sorta | Module / Package Blood | Statut | Gaps exacts & stratégie retenue |
|---|---|---|---|
| **FS atomique, locks, symlinks, XDG** | `std/sys/fs.blood`, `fs/lock.blood`, `host/dirs.blood` | **Prêt** (gap mineur) | `write_atomic`, `link_os` (fail `Exists`), `copy_file_with(.FailIfExists)`, `exchange`, `lstat`, `resolve`, `Fs.Lock`, `config_dir`/`state_dir`/`cache_dir`. **Gap** : `Fs.rename` écrase et `unix_publish_noreplace` est `priv`. **Stratégie** : `link_os` + `remove_os` (fichiers même volume) + mini FFI `renameat2(RENAME_NOREPLACE)` / `renameatx_np(RENAME_EXCL)` / `MoveFileExW(0)` dans `sorta_os` + fallback placeholder exclusif. |
| **xattrs & Finder/XDG tags** | Absent de `std/sys/` | **Absent** | FFI POSIX (`lgetxattr`/`lsetxattr`/`llistxattr`/`lremovexattr` buffer dynamique) dans `sorta_os` + `pkg/objc` (`NSURLTagNamesKey`) sur macOS. |
| **Corbeille OS (Trash)** | Absent de `std/sys/` & `ui.desktop` | **Absent** | **Linux** : pur Blood FreeDesktop Trash (`.Trash/$uid` sticky bit + `.Trash-$uid`, chemins relatifs, anti-symlink) ; **macOS** : `pkg/objc` (`NSFileManager trashItemAtURL`) ; **Windows** : FFI COM `IFileOperation`. |
| **Surveillance récursive FS** | `pkg/watch/` + `std/sys/pal/watch/` | **Prêt** | Pur Blood, **0 C** : FSEvents (macOS), `inotify`+`epoll` (Linux), `ReadDirectoryChangesExW`+IOCP (Windows), `Coalescer`, `Overflow`. **Gaps** : pas d'événement `Rename` appairé ; refuse `MemFs` (`allows_native_watch() == false`). **Stratégie** : abstraire derrière `service sorta_os.WatchSource` (`Live` / `Fake`). |
| **Parcours arborescence & globs** | `pkg/walk/` | **Prêt** | Pur Blood (`getattrlistbulk` macOS, `par_walk` jusqu'à 32 workers, glob linéaire anti-ReDoS, `.gitignore`, `one_file_system`, `max_depth`). Zéro gap. |
| **YAML règles (R/W)** | `pkg/yaml/` | **Partiel** | Lecture YAML 1.2.2 SIMD anti-DoS (`caps: []`). **Gaps** : `Doc` lecture seule, pas de builder AST, commentaires `#` perdus au parsing. **Stratégie** : `pkg/yaml` en lecture + sérialiseur YAML structuré pur Blood dans `sorta_parsers`. |
| **Regex** | `pkg/regex/` | **Prêt** | `caps: []`, DFA linéaire anti-ReDoS, PikeVM (groupes nommés), PCRE borné, UCD 16.0.0, Teddy/Aho-Corasick. |
| **Recherche floue** | `pkg/fuzzy/` | **Prêt** | `caps: []`, Smith-Waterman + syntaxe `fzf`, zéro alloc à chaud. Parfait pour `⌘K` / pickers. |
| **Unicode (NFC/NFKC/graphèmes)** | `std/text/norm.blood`, `std/unicode.blood` | **Prêt** | Unicode 18.0.0 (UAX #15, UAX #29, case folding). *(Attention : `pkg/text` ne contient que `text.font` TTF/OTF).* |
| **ZIP / Compression** | `pkg/zip/`, `std/compress/` | **Prêt** | `caps: []`, ZIP64, anti-zip-bomb (`max_entries`, `max_inflated_bytes`, ratio ≤ 1032:1). **Gaps** : opère sur `[u8]` en RAM (pas de streaming disque), refuse ZIP chiffrés et CP437. Suffisant avec `Fs.read_regular_bounded`. |
| **Office & EPUB (DOCX/XLSX/PPTX/ODT/EPUB)** | `pkg/zip/` + `pkg/xml/` | **Prêt** (à assembler) | `xml.Scanner` incrémental anti-XXE (`caps: []`), testé sur vrais OOXML. Écrire extracteurs purs dans `sorta_parsers` (~400 lignes). |
| **HTML → texte** | `pkg/html/` | **Partiel (piège)** | `pkg/html` ne fournit que templating + **décodeur des 2 231 entités WHATWG** (`decode_entities`), **aucun stripper de balises**. Écrire tokenizer pur Blood + `html.decode_entities`. |
| **PDF texte & métadonnées** | `pkg/pdf/` | **Partiel (critique)** | `caps: []`, lit `/Info` (`doc.info_ref`) et compte pages. **Gap critique** : `extract_all_text` échoue (`Unsupported`) sur les polices Type0, Type3, embarquées ou `/ToUnicode` (majorité des PDF réels) et ignore Form XObjects. **Stratégie** : `pkg/pdf` pour `/Info` + fast-path ; `PDFKit` (`pkg/objc`) macOS ; `pdftotext` (`Process` borné) Linux/Win ; CMap pur Blood en v2. |
| **OCR local** | Absent | **Absent** | macOS `Vision.framework` (`pkg/objc`) ; Linux `tesseract` + `pdftoppm` (`std.sys.Process`, `timeout_ns`) ; Windows `Windows.Media.Ocr`. |
| **Images, miniatures, EXIF, HEIC** | `pkg/image/` | **Partiel** | `caps: []`, décode/encode PNG/JPEG/GIF/WebP/BMP/TIFF 6.0, `resample` Lanczos3, `LodCache`. **Gaps** : **zéro EXIF** (`DateTimeOriginal`/GPS/`Orientation`), **zéro HEIC/AVIF/RAW**. **Stratégie** : parseur EXIF/IFD + ISO BMFF pur Blood dans `sorta_parsers` ; HEIC via `sips`/`ImageIO` (macOS) ou `heif-dec`/`magick` (Linux). |
| **Audio tags (ID3/FLAC/Ogg/MP4)** | `pkg/audio/` | **Absent** | `pkg/audio` fait uniquement synthèse/DSP/WAV PCM (zéro tags). **Stratégie** : parseur headers binaires pur Blood dans `sorta_parsers` (~700 lignes, `caps: []`). |
| **Journal Undo, historique, cache, FTS** | `pkg/bsqlite/` + `pkg/sql/sqlite/` | **Prêt (très fort)** | SQLite 3 pur Blood, WAL, FTS5 (`unicode61`), JSON1, `@derive(sql.Table)`, `sql.sqlite.Memory`. **Règles d'usage** : exécuter `PRAGMA synchronous = FULL` + `fullfsync = ON`, `wal_checkpoint(FULL)` régulier (plafond WAL **262 144 frames** = 1 GiB), `*_with_key` (SipHash), attention verrou exclusif sous Windows. |
| **Dates & TZ** | `std/time.blood`, `pkg/time/` | **Prêt** | Calendrier proleptique, `Clock` injectable, TZif v1–v4 complet. |
| **Hash / déduplication** | `std/hash.blood`, `std/crypto/sha256.blood` | **Prêt** (local) | `Xxh64`, `blake3`, `sha256` pur Blood. Non audités cryptographiquement (`SECURITY.md`) : OK pour déduplication locale, jamais pour secrets. |
| **CLI & TUI** | `std/cli/`, `pkg/tui/`, `pkg/terminal/` | **Prêt** | `@derive(cli.Command)`, `OsPath` raw bytes, complétions shell ; TUI pur Blood zéro GPU (`VList` Fenwick, `tui.kit`, `tui.TestApp`). |
| **Interop macOS** | `pkg/objc/` | **Prêt** (caveat) | `Retained<T>`, `ObjcBlock`, `MainThread`, `blood_objc_try`. **Caveat** : `blood check` global sur package dépendant de `objc` échoue sur 7 helpers inutilisés de `class_builder.blood` → isoler dans `sorta_os` et utiliser `blood build` / `blood check <entry>`. |

---

## 3. Analyse critique de `pkg/ui` vs `sorta-app`

### 3.1 Capacités déjà livrées par `pkg/ui` (+ `ui.app`, `ui.desktop`, `ui.kit`)
- **Architecture** : déclaratif GPU (`draw`/`on`), Metal/AppKit (macOS), Vulkan+Wayland/XCB (Linux), D3D12/Win32 (Windows), tests headless `ui.FakeShell` + `ui.OutlineText` + `ui.desktop.Host.Memory`.
- **Widgets & performance** : `v.list` (`ui.VList`) virtualisé, `v.image` + `image.LodCache`, `v.field`/`v.editor`, `ui.kit` complet (accordion, button, card, checkbox, dialog, drawer, menu, popover, progress, radio, rolling_number, segments, select, skeleton, slider, spinner, switch, tabs, toast, tooltip), ressorts `motion.Spring`, `frost`/`glass`.
- **Multi-fenêtres & fond** : jusqu'à 16 fenêtres (`Standard` + `Toolbar.Unified`, `FloatingPanel`, `OverlayHud`), `QuitPolicy.Explicit`, `Shell.fd` (réveil sans polling via GCD macOS / `poll` Linux).
- **Global Hotkeys (`Window.register_hotkey`)** : déjà opérationnels sur **macOS** (Carbon `RegisterEventHotKey`) et **Windows** (Win32 `RegisterHotKey`) ; no-op sur Linux.
- **Intégrations desktop (`ui.desktop`)** : sur macOS, `open_files`/`save_file`, `reveal_file`, `open_url`, `set_dock_badge`, notifications, clipboard fichiers/PNG, `CredentialHost`, `NSAlert`.

### 3.2 Gaps `pkg/ui` par plateforme et stratégie de contournement

| Capacité `sorta-app` | macOS | Linux | Windows | Stratégie |
|---|---|---|---|---|
| **File Drag & Drop OS** | Absent (`CAP_FILE_DROP` `Reserved`) | Absent (`wl_clip_dd_drop` no-op) | Absent | macOS : shim `NSDraggingDestination` via `pkg/objc` + `blood_mac_nswindow` dans `sorta_os` ; Linux : shim Wayland/XCB + `open_files` / clipboard en attendant `pkg/ui`. |
| **System Tray / Menu bar** | Absent | Absent | Absent | macOS : `NSStatusBar` via `pkg/objc` + `QuitPolicy.Explicit` + `UI_CAP_DOCK_ICON` ; Linux : `StatusNotifierItem` (D-Bus) ; Windows : `Shell_NotifyIcon`. |
| **Quick Look / Aperçu** | Absent | Absent | Absent | macOS : `QLPreviewPanel` + `QLThumbnailGenerator` via `pkg/objc` ; Linux/Win : modale `pkg/ui` (`v.image` + texte extrait). |
| **File pickers / Reveal / Notifications** | **Prêt** (`ui.desktop`) | **Stub 100 % `Unsupported`** | Partiel (COM, pas de notifs) | Linux : backend `xdg-desktop-portal` (D-Bus) + fallback `zenity`/`xdg-open` dans `sorta_os`. |
| **Global Hotkey (`Ctrl+Alt+K`)** | **Prêt** | No-op | **Prêt** | Linux : portail Wayland `GlobalShortcuts` (ou X11) dans `sorta_os`. |
| **Accessibilité / IME / Glass** | **Prêt** | Absent (`A11Y == 0`, pas d'IME Wayland, pas de `glass`) | Partiel | Sur Linux, proposer `sorta_cli` + `pkg/tui` comme interface principale tant que le backend Linux `pkg/ui` mûrit. |
| **Prérequis build Linux** | Xcode CLT 16.3+, macOS 15+ Apple Silicon | **Clang 19+**, Vulkan, **`wgpu-native` v29** (wrapper `BLOOD_CC`, 192 MiB réservés par défaut) | Expérimental `0.x` | Documenter le build custom `wgpu-native` avec `wgt::MemoryHints::MemoryUsage` (ramène l'empreinte à 12 MiB). |

---

## 4. Pièges Blood v0.0.28 & plan de durcissement Linux

### 4.1 Pièges langage & runtime (`docs/guide/traps.md`, `SECURITY.md`)
- **Hash-flooding** : `std.Map`, `std.Set`, `std.OrderedMap` ont un hachage prédictible → **obligatoire** d'utiliser `std.SecureMap` et `bsqlite.*_with_key` sur toute clé issue du FS ou de fichiers.
- **Traps runtime (exit `101`, `defer` NON exécutés)** :
  - Arithmétique checked par défaut ; casts d'entiers silencieusement wrapping (`(-4i64).to_u64()`) → toujours borner (`clamp`) avant conversion.
  - Slicing UTF-8 `s[a..b]` trappe sur frontière non scalaire ; `push_byte` exige ASCII → utiliser `std.bytes.Bytes` puis `to_str()?`.
  - `requires`/`ensures` sont des assertions runtime, pas des preuves statiques.
  - Pas de TCO garanti → utiliser `loop` + `continue(...)` sur les parcours profonds.
- **Clones cachés & performances** : `Vec.get(i)`, `Map.get(k)`, `json.Value.get` clonent → préférer `get_view` / `v[i]` / `get_view_str` ; éviter `match move` sur enum récursif sans `Box<T>` ou arena indexé (`Vec`).
- **Expressivité** : chemins qualifiés complets partout (pas d'imports courts), pas de `dyn Trait` (utiliser des `enum` fermés ou `service`+`layer`), closures capturantes non stockables dans des structs (handles typés / inline), commentaires `//` uniquement, mots-clés `region`/`recur`/`test` à échapper (`r#test`).

### 4.2 Maturité & sécurité CI
- Ownership checker pre-alpha (`.github/SECURITY.md`) → CI systématique avec `blood test --guard`, `--asan`, `--tsan`.
- `std.crypto` et `blake3` non audités → usage strictement limité à la déduplication/empreintes locales (jamais de chiffrement de secrets ; utiliser `ui.desktop.CredentialHost` / Keychain OS si besoin).

### 4.3 Durcissement des 12 faiblesses Linux du code Rust upstream
Chaque faiblesse relevée dans `crates/sorta-core/src/platform.rs`, `trash.rs`, `actions/convert.rs` et `notices.rs` est corrigée dès la conception de `sorta_os` :

1. **`written_now` fiable** : corréler `/proc/<pid>/fd/*` + `fdinfo` par **`(dev, ino)`** (via `stat` sur le fd) plutôt que par comparaison de chemin exact, + détection `flock`/`fcntl` (`is_in_use`).
2. **Suivi d'inodes au-delà de 50 000 entrées** : index `(dev, ino) -> path` maintenu dans `bsqlite` (mis à jour au scan/watch) au lieu d'un parcours linéaire plafonné à 50 000.
3. **Corbeille FreeDesktop conforme** : support de `.Trash/$uid` (vérification sticky bit `01000` et non-symlink) en plus de `.Trash-$uid`, écriture de `Path=` **relatif au point de montage** sur volumes secondaires, et validation anti-symlink sur `files/` et `info/`.
4. **Quarantaine renforcée sous Linux** : en plus de `user.xdg.origin.url`, registre de confiance local dans `bsqlite` (`trusted_configs(path, sha256)`) — un `.sorta/config` inconnu découvert dans un dossier non approuvé reste désactivé jusqu'à approbation utilisateur.
5. **Tags XDG natifs (`user.xdg.tags`)** : activer `HAS_TAGS = true` sous Linux (interopérable avec KDE Dolphin / Baloo) au lieu de le limiter à `#[cfg(test)]`.
6. **Préservation des xattrs après conversion d'images** : appeler `copy_notes` sous Linux (pas uniquement sur macOS) afin de ne pas perdre `user.xdg.origin.url` / `user.xdg.tags`.
7. **`copy_notes` dynamique & anti-symlink** : redimensionner dynamiquement le buffer `llistxattr`/`lgetxattr` (suppression du plafond silencieux 64 KiB) et utiliser **`lsetxattr`** (jamais `setxattr`).
8. **Détection `FS_IMMUTABLE_FL` / `FS_APPEND_FL`** : interroger `FS_IOC_GETFLAGS` via `ioctl` dans `sorta_os` pour éviter qu'un `move_across` ne duplique un fichier `chattr +i` avant d'échouer à supprimer la source.
9. **Fichiers `.hidden` & montages FUSE/cloud** : respecter les fichiers `.hidden` de Nautilus/Dolphin et détecter les montages FUSE distants (`rclone`/`gvfs`) pour éviter de déclencher des téléchargements non voulus.
10. **Parseur `recently-used.xbel` propre** : parser via `pkg/xml` (décodage complet des entités + rechargement sur changement de `mtime` au lieu d'un `OnceLock` figé à vie).
11. **`arrived` sur FS sans `btime`** : enregistrer la première date d'observation (`first_seen`) par `(dev, ino)` dans `bsqlite` pour pallier `created == 0` sur ext3/réseau.
12. **Gestion dédiée `inotify` `ENOSPC`** : diagnostiquer explicitement l'épuisement de `fs.inotify.max_user_watches`, afficher une notice actionable (commande `sysctl`) et basculer proprement en polling sans boucle d'erreur silencieuse.

---

## 5. Stratégie de tests et vérification formelle (4 couches)

### Couche 1 — Tests déterministes 100 % en mémoire (cacheables par `blood test`)
```blood
provide {
    std.sys.MemFs,           // FS RAM complet (inodes, hardlinks, symlinks, locks)
    std.sys.Clock.Test,      // Horloge contrôlée
    std.sys.Env.Test,        // Env isolé
    std.sys.Stdio.Capture,   // Capture CLI
    sql.sqlite.Memory,       // Base Undo/Historique bsqlite en RAM
    ui.desktop.Host.Memory,  // Dialogues / notifications simulés
} { ... }
```
Tous les tests unitaires et d'intégration de `sorta_words`, `sorta_parsers`, `sorta_core`, `sorta_cli`, `tui.TestApp` et `ui.FakeShell` tournent sans disque réel ni GPU, avec mise en cache incrémentale des verdicts.

### Couche 2 — Simulation de crash & coupures de courant (`std.sim.SimFs` + `Tasks.Deterministic`)
- Exploiter `std.sim.SimFs` (double état `live` vs `disk` après `sync`/`sync_dir_os`, renames en attente, `sim_fs_crash` sur graine) et `SimFsFaults` (`eio_at`, `space`/`ENOSPC`, `read_eio_at`, `meta_eio_at`, `short_write_at`, `drop_dirty_on_sync_eio`, `subsector_tear`) sous `blood test --engine vm`.
- Injecter des coupures entre création du hardlink, suppression source, écriture reçu et commit WAL `bsqlite`, puis exécuter `Recover` et vérifier : **aucun contenu perdu, aucun fichier tiers écrasé**.

### Couche 3 — Property-Based Testing, fuzzing et tests différentiels (`std.Tape` + `pkg/verify`)
- Fuzzing `std.Tape` (`blood test --fuzz`, shrinking ShortLex, rejeu `bt1_` + `TrialOptions { regress }`) sur chaque parseur de `sorta_parsers` et `sorta_words`.
- Propriétés : idempotence de `clean`/`case`/`pattern`/`collision_key`, validité chemin (zéro `/`, `\`, `\0`, `..`, noms réservés Windows, `<= 255` octets).
- Test différentiel (`verify.compare`) : évaluateur de règles optimisé (préfiltres `regex`/cache) vs oracle naïf ligne par ligne.

### Couche 4 — Model Checking exhaustif, Liveness, Raffinement & Mutation Gates (`pkg/verify`)
1. **Preuve anti-écrasement (`Spec.explore` + `Spec.refine_out`)** :
   - Modèle fini (3–4 chemins, 2–3 inodes/contenus, collisions, symlinks, race `ExternalCreateAtDest`).
   - Symétrie `verify.Symmetric` + `sp.fold()` → `Proof.Proved` que `multiset(contents)` est conservé et qu'aucune cible préexistante ne change de contenu.
   - `sp.refine_out` relie le modèle abstrait au vrai exécuteur `sorta_core` sur `MemFs`.
2. **Preuve Undo / Recover (`Spec.explore(.{ deadlock: true })` + `Spec.liveness`)** :
   - Automate `Idle -> Planned -> Journaled -> Applied -> Committed` avec transition `Crash` à chaque état + `Recover` + `Undo`.
   - Sûreté (`Undo(Commit(S)) == S` ou refus sans écrasement) + vivacité Tarjan SCC (`Property.LeadsTo` : toute transaction `Planned` atteint `Committed` ou `RolledBack`).
3. **Preuve anti-boucle du watcher (`Spec.explore` + `Spec.liveness` + `ReachTracker`)** :
   - File d'événements `Watch` bornée avec auto-événements (`SelfMove`), `Overflow`, règles cycliques (`A -> B`, `B -> A`).
   - Vivacité `Property.Eventually` (quiescence garantie) + anti-vacuité `ReachTracker` (`self_event_suppressed`, `collision_disambiguated`, `overflow_rescan_recovered`, `no_overwrite`).
4. **Mutation Gates & Budgets (`verify.breaks`, `@budget`)** :
   - Mutants intentionnels en CI (remplacer `link_os` par `Fs.rename` écrasant, retirer `fsync`, désactiver l'anti-boucle) vérifiés par `verify.breaks(...).assert_caught()`.
   - `@budget(max_heap_allocs: 0)` sur les chemins chauds (matching de règles, warm-frame `draw` UI).
