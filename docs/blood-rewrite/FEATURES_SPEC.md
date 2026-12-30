# Spécification fonctionnelle et technique de référence — Sorta (v0.21.0)

Inventaire exhaustif des fonctionnalités extraites du code source Rust de `electr1fy0/sorta` (`crates/sorta-core`, `sorta-convert`, `sorta-read`, `sorta-words`, `sorta-cli`, `sorta-app`, `sorta-thumbnail`, `raycast/`), servant de contrat de parité pour la réécriture en Blood.

> **Note de périmètre fork Blood** : le crate `sorta-update`, les commandes CLI `update` / `finish-update`, le thread `sorta-update` dans l'app, le compteur `get.trysorta.app` et Umami sont **volontairement exclus** de la réécriture (garantie zéro `.Net` / zéro télémétrie).

---

## 1. Moteur de règles, configuration, conditions, actions & renommage

### 1.1 Schéma de configuration YAML (`crates/sorta-core/src/config.rs`)
- Taille maximale : `MAX_CONFIG_BYTES = 1 MiB` (`sorta.rs`).
- **Champs racine (`YamlConfig`)** : `top_rule_wins: bool`, `rules: Vec<YamlRule>`, `ignore: Vec<String>`.
- **Les 37 champs reconnus d'une règle (`RULE_FIELDS`)** :
  - **Identité & destination** : `name`, `folder` (relatif ou absolu/`~/`, supporte `{year}`, `{month}`, `{day}`, `{date}`), `trash`, `stay`, `compress`, `subfolders`, `priority: i64` (`< 0` ⇒ désactivée).
  - **Matching nom** : `keywords` (mots-clés, `.ext`, `*`, `regex(...)`, préfixe `!`), `regex` (préfixe `!` supporté), `all_of` (liste de groupes OU combinés en ET), `match: "any" | "all"` (défaut `"any"`), `catch_all`.
  - **Modificateurs & cible** : `fit` (mots séparés par espaces parmi `any`, `all`, `folders`, `tags`).
  - **Conditions fichiers** : `older_than` (accepte `<age>`, `not(<age>)` pour `newer_than`, `unused(<age>)` pour `unused_for`), `larger_than`, `smaller_than`, `from` (`str | [str]`, `not(...)`), `text` (`str | [str]`, `not(...)`), `tag` (`str | [str]`, `not(...)`), `extra_copy`.
  - **Conditions dossiers (`fit: folders`)** : `mostly`, `only_has`, `has_type`, `has_no_type`, `has_name`, `empty`.
  - **Renommage (`Recipe`)** : `clean`, `replace`, `replace_with`, `replace_regex`, `rename` (pattern), `case` (`snake|kebab|camel|pascal|upper|lower|title`).
  - **Actions complémentaires (`Extras`)** : `convert` (`jpg|jpeg|png`), `copy_to`, `run`, `add_tag`, `remove_tag`.
- **Sécurité parsing YAML** :
  - Préservation des champs inconnus avec avertissement + `.backup` avant réécriture.
  - Toute règle `trash: true` contenant un champ inconnu est **intégralement ignorée**.
  - Garde anti-élargissement : règle ignorée si une condition commencée est vide/invalide ou si un matcher échoue alors que `trash`, `match: all`, une négation est perdue ou qu'il ne reste plus aucun matcher.
- **Compatibilité legacy** :
  - **Shorthand v0.7.0 (`config.rs`)** : `#`/`//` commentaires, `!<glob>` → `ignore`, `<Dossier> = <mot1>, <mot2>, ...` (`regex(...)` préservé ; dernier `*` gagne ; autres mots traités en `Keyword`).
  - **Historique v0.7.0 (`legacy.rs`)** : lecture seule du JSONL `<data_dir>/history`.
- **Priorité & ordonnancement (`Config::arrange`)** :
  - `top_rule_wins: true` (défaut actuel) : ordre du fichier conservé, tri stable par `Reverse(priority.max(0))`.
  - Règles désactivées (`priority: -1`, `off = true`) conservées à leur position ; règles fallback/catch-all (`only_if.is_empty()` et `[[CatchAll]]`) maintenues en fin de liste (`Config::movable()`).
- **Templates (`templates.rs`)** : stockés dans `<data_dir>/templates` (`templates: [{name?, rules: [...]}]`). Défauts intégrés : **By type** (`default_config.yaml` sans `Installers`) et **By month** (`folder: '{year}-{month}', catch_all: true`).
- **Résolution automatique du fichier de config (`sorta.rs`)** :
  1. `<data_dir>/folders/<nom>-<sha256(canonical_root)[..12]>/config` (fallback si dossier non inscriptible ou `$HOME`)
  2. `<root>/.sorta/config` (défaut en écriture)
  3. `<data_dir>/config` (config globale héritée, lecture seule).
  - Si `<root>/.sorta/config` est détecté comme téléchargé (`is_download`), toutes ses règles sont chargées avec `off = true` + warning.

### 1.2 Conditions fichiers & dossiers (`conditions.rs`, `folders.rs`, `config.rs`)
- **Matching nom** : `CatchAll` (`*`), `Keyword` (sous-chaîne NFC insensible à la casse), `Extension` (suffixe `.ext` NFC insensible à la casse), `Regex` (sensible à la casse sauf `(?i)`). Positionnement `Start`/`End`/`Whole` encodé en regex `(?i)`. Négation `!`. Forme normale conjonctive (`words: Vec<Vec<Matcher>>`) ou disjonction globale (`fit: any`).
- **6 catégories prédéfinies (`KINDS`, `default_config.yaml`)** :
  - **Documents (15)** : `.pdf .doc .docx .odt .rtf .txt .md .epub .xls .xlsx .ods .csv .ppt .pptx .odp`
  - **Images (10)** : `.jpg .jpeg .png .gif .webp .heic .svg .tif .tiff .bmp`
  - **Videos (6)** : `.mp4 .mov .mkv .avi .webm .m4v`
  - **Music (6)** : `.mp3 .m4a .wav .flac .aac .ogg`
  - **Archives (8)** : `.zip .rar .7z .tar .gz .tgz .bz2 .xz`
  - **Installers (7)** : `.dmg .exe .msi .deb .rpm .appimage .iso`
- **18 conditions évaluées par coût croissant (`why_not()`)** :
  1. `larger_than` / 2. `smaller_than` : base décimale (`KB=10^3` .. `TB=10^12`, `[1, 10^18)`).
  3. `extra_copy` : doublon SHA-256 conservant toujours un `keeper`.
  4. `older_than` / 5. `newer_than` (`not(<age>)`) : sur `arrived = max(mod_time, created, macOS ATTR_CMN_ADDEDTIME)`. Unités `minute`, `hour`, `day` (défaut), `week`, `month`, `year` (8 langues). Les règles d'âge en jours+ (hors `fit: any`) activent `by_age()` pour re-trier des fichiers déjà dans des dossiers de règles non datés.
  6. `unused_for` (`unused(<age>)`) : `max(arrived, opened) < now - age` (macOS `com.apple.lastuseddate#PS`, Windows `Recent/*.lnk`, Linux `recently-used.xbel`).
  7–12. **Dossiers (`fit: folders`)** : `mostly` (`count * 2 > total`), `only_has` (≥1 fichier, 100 % du type), `empty` (`!has_files`, ignore `._*`, `.ds_store`, `thumbs.db`, `desktop.ini`, `ehthumbs.db`, `icon\r`), `has_type`, `has_no_type`, `has_name` (`squash`). Parcours `survey()` borné à `LIMIT = 100_000` entrées avec `digest` SHA-256 anti-TOCTOU ; si une règle fichier *au-dessus* réclame un fichier interne, celui-ci part au tour 1 et le dossier au tour 2.
  13–14. `tag` / `not(tag)` : Finder tags macOS (et XDG tags sous Linux dans notre fork Blood).
  15–16. `from` / `not(from)` : origine web (domaine + sous-domaines, préfixe de chemin, ignore `www.`/`blob:`/port, sous-chaîne non-URL).
  17–18. `text` / `not(text)` : présence/absence dans le texte/OCR après `squash` (NFKC + minuscules + suppression de tous les blancs). En mode `quick`, renvoie `unread` ; en erreur de lecture, renvoie `false`.

### 1.3 Actions, ordre d'exécution & validations (`actions/`, `config.rs`, `transactions.rs`)
- **Actions principales** : `move` (`folder` relatif/absolu/`~/` + `{year}`/`{month}`/`{day}`/`{date}` ; hors `~`, préfixe fixe obligatoire pour prévenir écriture sur montage démonté), `trash`, `compress` (fusion dans `<folder>.zip` via `.sorta-packing-<id>` `0o600`, `Stored` pour 18 extensions déjà compressées sinon `Deflated`, double SHA-256 écriture + relecture, original en Corbeille), `stay`/`leave`.
- **Actions complémentaires** :
  - `copy_to` : compteur jusqu'à `MOST_COPIES = 1000`, no-op si contenu identique présent, reçu `Made`.
  - `convert: jpg | png` (`sorta-convert`) : sources `heic/heif/jpg/jpeg/png/tif/tiff/bmp/webp` ; ignore GIF et images animées/multi-pages (`acTL`, `WEBPVP8X` bit 1, TIFF > 1 page) ; qualité JPEG 90, alpha sur fond blanc, orientation EXIF appliquée puis tag retiré, préservation EXIF + ICC + xattrs + `mtime` ; original envoyé à la Corbeille après vérification anti-TOCTOU.
  - `add_tag` / `remove_tag` : 7 couleurs Finder standard (`1..7`), insensible casse/NFD.
  - `run: <cmd>` : allowlist stricte par chaîne exacte dans `<data_dir>/commands.json`, exécutée **hors verrou** dans le dossier parent, timeout `300 s`, fichier passé via `SORTA_FILE` et `$1` (jamais interpolé), `stderr` dans fichier `0o600` (max 200 chars), kill du process group entier au timeout.
- **Ordre d'exécution d'un tour** : `run` (moves/renames + staging) → `convert` → `tag` → `copy` → `pack` → `trash` → `unpack` → commit `Done` + nettoyage + libération `.lock` → `run_commands` (hors verrou).
- **Incompatibilités (`Rule::checked`)** : `stay`+`trash` interdit ; `trash` interdit `run` et efface `tags`/`untags`/`convert` ; `compress` interdit `trash`/`stay`/`folders`/`run` et efface `convert`/`names`/`tags`/`untags` ; `stay` interdit `copy_to`/`run` ; `folders` force `subfolders = false` et interdit extensions dans `words`, `unused_for`, `from`, `text`, `extra_copy`, `compress`, `convert`, `copy_to`, `run`.

### 1.4 Pipeline de renommage (`names/`, `case.rs`)
Extension préservée par `names::split()` (1–12 alphanum ASCII, exclut purement numérique sauf 3 chiffres `.001`, préserve `.tar.*`).
1. **`clean`** : `\u{a0}`/`\u{202f}` → espace, `%20` → espace si aucun espace présent, retrait préfixes `copy (N) of `, boucle fin de nom `LEFTOVER` (`(1)..(9)`, `copy`, `copy 1..99`, `final`, `final 1..99`) + `VERSION` (`v\d+(\.\d+)*`) uniquement si adjacent à un leftover, protection `hard|fair|true|carbon|master|soft copy`, reformatage 5 formats de dates (`1900..2099`) en `YYYY-MM-DD[ HH.MM[.SS]]`, `drops_a_version()` anti-collision.
2. **`replace`** : littéral NFC/NFD insensible casse ou regex avec `$1`, sans jamais couper avant un diacritique combinant.
3. **`pattern`** : 18 blocs (`{name}`, `{number[:1..9]}` défaut `001`, `{date}`, `{time}`, `{year}`, `{month}`, `{day}`, `{folder}`, `{place}`, `{region}`, `{country}`, `{camera}`, `{artist}`, `{album}`, `{title}`, `{track}`, `{author}`, `{found date}`) + `{after:WORDS}` (frontières `\b`, coupe avant `\t` ou `3+` espaces, date/code/max 8 mots, `tidy` ≤ 100 chars) + fallbacks `{a|b|c}`. Priorité date `when()` : EXIF/vidéo → date dans le nom → PDF created → `mtime`. Tri naturel pour `{number}`, même numéro pour paires `(parent, stem)`.
4. **`case`** : `snake`, `kebab`, `camel`, `pascal`, `upper`, `lower`, `title` (préserve `YYYY-MM-DD`, `Mc*`, `iPhone`/`eBay`, `Q&A`).
- **Idempotence** : `Shape::strict` / `Shape::nameless`, `Recipe::made()`, `Recipe::surely_made()`, `Rule::has_named()`.

### 1.5 Extraction documents, OCR, métadonnées & GeoNames (`document.rs`, `sorta-read`, `details.rs`, `places.rs`)
- **Limites** : PDF ≤ 100 Mo (`TEXT_PAGES = 20`, `SCAN_PAGES = 3`, `FEW_LETTERS = 40`), images 26 o – 40 Mo, texte ≤ 500 Ko, Office ZIP ≤ 20 entrées et ≤ 2 Mo/entrée décompressée.
- **Formats texte** : `.pdf` (texte + fallback OCR si < 40 alphanum et images détectées), images OCR (10 formats), `.txt`/`.md`/`.csv`/`.tsv` (UTF-16 BOM / UTF-8 / Windows-1252), `.html`/`.htm`, `.docx`, `.pptx`, `.xlsx`, `.odt`, `.ods`, `.odp`, `.epub`.
- **OCR local** : macOS Vision (`VNRecognizeTextRequest`, 2 files, Accurate 12 s → Fast 15 s / fallback Tesseract) ; Windows `Windows.Media.Ocr` + `Windows.Data.Pdf` (2000 px) ; Linux `tesseract` (`OMP_THREAD_LIMIT=1`) + `pdftoppm -r 200 -png` (timeout 60 s, 256 MiB max).
- **Métadonnées** : Photos (18 ext : `taken`, GPS, `camera`), Vidéos (6 ext), Musique (11 ext : `artist`/`album_artist`, `album`, `title`, `track`, `year`), PDF (`title` filtré, `author`, `created`). Cache mémoire `(dev, ino, size, mtime)` sans mettre en cache les échecs OCR.
- **GeoNames (`places.bin`)** : 1 292 527 o compressés zlib-9, layout colonnaire (`u32 count`, `i16 lat`, `i16 lon`, `u8 radius_100m`), texte `\t<country>\t<region>\n<city>`, lookup équirectangulaire `<= 50 km` minimisant `distance - radius_km`.

---

## 2. Sûreté, moteur transactionnel, doublons, fichiers liés & surveillance

### 2.1 Cycle transactionnel, anti-TOCTOU, Undo / Recover / Rewind
- **Compilation (`compile.rs`)** : `number_taken` (`2..10_000` en `Mode::Sort`, synchrone par groupe lié) → boucle à point fixe `compile` validant chemins, `linked::held`, `places::Trusted`, collisions (`collision_key`), `blocked_parent`, cible libre (`Leaving::frees`), propageant tout rejet au groupe `with` → `op_<sha256[..16]>`.
- **Tokens** :
  - Preview persisté (`previews.rs`) : `token = sha256(json)[..32]`, TTL **24 h**, vérifié à la relecture.
  - Review token (`review.rs`) : 16 hex déterministes indépendants de `plan.id` / `created_at`.
- **Verrouillage & intention** : verrou global `.lock` (attente max `10 s`), blocage si transaction `Applying | NeedsAttention` sur le dossier (`recovery_required`), filtrage `--only` (exclut `optional: true` par défaut).
- **Anti-TOCTOU systématique** : `root.fingerprint.same_object` ; `elsewhere::check_destination` avant chaque opération externe ; double encadrement `stat -> open -> fstat -> read -> fstat -> stat` (`hash_unchanged`) ; re-hash SHA-256 complet du `keeper` et des doublons avant `apply` ; re-`folders::survey` digest pour les dossiers ; re-vérif source avant suppression sur `convert`, `pack` et `move_across`.
- **Anti-écrasement** : `rename_new` (`RENAME_NOREPLACE` / `MoveFileExW(0)` + fallback placeholder exclusif) ; staging `.sorta/staging/<id>/<n>` pour swaps/cycles/casse seule ; reçus atomiques avant effets de bord (`*.copy`, `*.converted`, `*.tags`, `*.zip`, cross-device).
- **Undo / Redo / Recover / Rewind** :
  - `Undo` : suivi des dossiers renommés (`follow_renames`), tolérance aux éditions par remplacement atomique (`past::Checks::is_still`), undo partiel ou par lot (`put_back`), restauration depuis Corbeille ou extraction sécurisée depuis zip (`size + 1` anti-zip-bomb), reprise conditionnelle des copies/conversions uniquement si `Made::untouched`, inversion tags.
  - `Recover` : parcours des `turns` en ordre inverse, localisation `Stage | Source | Destination | Lost`, récupération `.sorta-source-*`, nettoyage des temporaires `.sorta-*`, reprise copies/zips uniquement si l'original est intact. `Dismiss` acquitte en `RolledBack`.
  - `Rewind` : simulation mémoire via overlay virtuel `Disk` sans toucher au disque, regroupement des `arrivals` par jour local, exécution `go_back(&ids)` / `go_forward(&undos)`.

### 2.2 Garde-fous (`guard.rs`, `ignore.rs`, `places.rs`, `paths.rs`)
- **Dossiers système (`system_folder`, refus absolu)** : `/`, chemins OS macOS/Linux/Windows, `~/.config`, `~/AppData/*`, et **dossiers de confiance (`places::Trusted`)** : tout `.git` + 21 chemins `AT_HOME` (`.ssh`, `.gnupg`, `.aws`, `.kube`, `.docker`, `autostart`, `systemd`, `LaunchAgents`, `Start Menu`, `PowerShell`…).
- **Dossiers protégés (`protected_folder`, contournables via `--anyway` / `allowed.json`)** : 6 VCS/vaults (`.git`, `.hg`, `.svn`, `.jj`, `.bzr`, `.obsidian`), 7 layouts composites (ML, Hyper-V, Unity, bare Git, restic, iOS backup, Minecraft), 28 manifestes + 29 signes + 25 extensions code, 8 extensions projet IDE, projets créatifs/recherche (18 `WORK_ENDINGS`, 17 `WORK_FILES`, LaTeX/Julia/R/MATLAB/notes), VMs (`.vmx`, `.vbox`, `.vmcx`, `.qcow2`), programmes, 44 extensions packages/bundles, avec exception sur 19 noms `PERSONAL` (`Downloads`, `Téléchargements`, `Desktop`, `Bureau`…).
- **Fichiers ignorés** : 19 suffixes `UNFINISHED` (et leur fichier voisin `X`), 8 globs `IN_USE`, `~$*` + 19 noms `is_housekeeping`, dossiers cachés, symlinks, placeholders cloud, changement de `device`, dossiers ayant leurs propres règles.
- **Anti-escape** : rejet `\0`, `\`, `..`, `.sorta`, noms réservés Windows (`CON`, `NUL`, `COM1..9`…), symlinks jamais suivis sur les cibles/parents, détection fichiers ouverts en écriture (`is_in_use` Windows, `lsof` macOS, `/proc` Linux).

### 2.3 Fichiers liés (`together.rs`, `linked.rs`) & Doublons (`duplicates.rs`, `across.rs`)
- **7 familles compagnons solidaires (`together.rs`, filiation transitive)** :
  1. `RAW` (12 ext) → `PHOTOS` (4 ext) — **exception Corbeille : RAW ne suit jamais en Corbeille**.
  2. Live Photo `.mov` → `.heic`/`.heif` ou `.jpg`/`.jpeg` caméra (`img_[e]<4+ chiffres>`).
  3. Sidecars (`.aae`, `.xmp`, `.thm`) → `RAW` > `PHOTOS` > `VIDEOS` (double ext prioritaire).
  4. Sous-titres (6 ext, retire jusqu'à 2 sous-ext ex. `.en.forced.srt`) → `VIDEOS` (7 ext).
  5. `.nfo` & `*-poster`/`*-fanart` → `VIDEOS`.
  6. SIG Shapefile (8 ext `.shx`..`.qmd`) → `.shp` (`needed`).
  7. Archives multi-parties (`.r00`..`.r999`, `.z00`..`.z999`) → `.rar`/`.zip` (`needed`).
- **Immobilisés (`linked.rs`)** : paires `HTML + _files/.files` ; fichiers `.m3u/.m3u8/.html/.htm/.cue` (≤ 1 Mo) et leurs cibles référencées ; cibles de symlinks sous `root`.
- **Doublons** : taille (> 0) → 8 KiB SHA-256 → SHA-256 complet (`g_<sha256[..16]>`, alerte hard links). Keeper = min sur `(copy_marks, created, mtime, len, rel)`. Auto-coché (`optional: false`) uniquement si `!needed` ET (`copy_marks` supérieur OU même dossier hors `Series` numérotées et hors 62 extensions `read_by_name`). Détection `FolderCopy` + multi-dossiers `Across`.

### 2.4 Surveillance temps réel (`watch.rs`, `notices.rs`)
- `NonRecursive` OS watcher + fallback polling (`15 s` si actif, `3 s` sinon, reconnexion `10 min`, throttling adaptatif `1..15 s`).
- État persisté `data_dir/watched/<sha256[..16]>.json` (`created`, `known`) ; stabilisation `settle = 5 s` / `settle_whole = 1 s` (post rename/`Close(Write)`) / `settle_grown = 30 s` ; détection `yt-dlp` (`.f<fmt>`/`.temp.`) ; backoff exponentiel `<= 10 min` (retry 1 groupe à la fois) ; batching dès `20` fichiers jusqu'à `30 s` ; programmation `Draft::due` pour règles d'âge.
- Anti-boucle : ignore `Access` non-`Close(Write)`, tracking `placed` dans dossiers cibles, `was_moved` / `came_back` sur fichiers remis en racine, et anti-ping-pong inter-dossiers surveillés via `came_from` / `was_in`.

---

## 3. CLI, Agents IA, Parseur NLP (`sorta-words`), i18n & Raycast

### 3.1 CLI complète & contrat `--json` (`crates/sorta-cli`)
- **Flags globaux** : `--json` (1 ligne JSON sur `stdout`, jamais interactif), `--yes`/`-y`, `--dry-run` (conflit `--yes`), `--anyway`.
- **Codes de sortie** : `0` succès (BrokenPipe propre), `1` erreur métier, `2` erreur d'usage/arguments.
- **17 sous-commandes à porter** *(hors `update` et `finish-update` retirés)* :
  `sort <DIR> [--rules FILE]`, `do <DIR> [FLAGS] [--keep G=P]`, `say <WORDS>... [--in DIR]`, `move <DIR> [LIST|stdin]`, `apply <TOKEN>... [--only ID,ID]`, `undo [DIR] [--id ID]`, `history [DIR]`, `rules [--in DIR] <list|add|edit|move|remove|off|on|ignore|unignore|allow|path|open>`, `templates <list|add|save|use|remove>`, `watch [DIR]`, `unwatch <DIR>`, `large <DIR> [-n N]`, `why <FILE> [--in DIR]`, `recover [--dismiss]`, `guide`, `skill`, `version`.
- **44 flags partagés (`Which + What`)** entre `do`, `rules add`, `rules edit` (`--without` sur 44 `Part`) et `templates add`.
- **Contrat JSON** : enveloppe `{"ok": true, "result": ...}` / `{"ok": false, "error": {"code", "message", "recovery_action?"}}`. Statuts : `preview` (`token`, `changes`, `skipped`, `unmatched`, `folder_copies`, `warnings`, `duplicate_groups`), `applied` (mono ou multi `folders`/`failed`), `unclear` (`why`, `typing`), `found` (`looked_in`, `folders`, `failed`).
- **Sécurité agents IA** : `sorta skill` (`SKILL.md`) → `sorta guide` (240 lignes) ; flux tokenisé `preview -> apply [--only]` ; `sorta move` stdin JSON ; `commands.json` jamais auto-autorisé hors TTY (`say` interdit `--run`) ; doublons `optional: true` jamais appliqués par `--yes` ; verrou fichier `lock_list("rules")`.

### 3.2 Parseur de langage naturel déterministe (`crates/sorta-words`)
- **0 LLM**, partagé entre `sorta say`, `⌘K` et le constructeur de règles.
- 47 variantes `Tag`, 5 `Value` (`Age`, `Size`, `Site`, `Place`, `Free`), 27 `Ask`, 17 `What` (chips `Part`).
- **8 langues** (`en`, `es`, `de`, `fr`, `pt`, `hi`, `ja`, `zh`) + chargement simultané de l'anglais. Support CJK sans espaces, Devanagari, guillemets multilingues, unités localisées (`Ko`/`Mo`/`Go`, `メガバイト`…).
- **Rigueur sémantique** : zéro devinette (`unknown` bloque toute action), état `typing` si le mot inconnu est en fin de saisie, refus des mots de négation verbale (`Tag::Refuse`), refus des **dates vagues avec Corbeille**, refus du mélange ET/OU non parenthésé.
- **Résolution `Spots`** : dossiers sidebar + jusqu'à 2 000 sous-dossiers, `in`/`except`/`to`, conservation de casse, déduplication multi-dossiers `own()` + `apart()`.
- **Auto-complétion & édition par chips** : `unfinished()` → `Slot::{Folder, Site, Tag}` ; édition directe du texte source + re-parsing (texte et chips ne divergent jamais).
- **Mode recherche seule (`finds`)** : filtres sans action → liste `status: "found"` sans créer de preview token.

### 3.3 Internationalisation & Extension Raycast
- **i18n (`i18n.rs`, `lang/*.json`)** : 7 fichiers × **1 169 clés** (1 124 simples + 45 pluriels), disambiguïsation `##contexte`, macros `t!`/`tn!`/`n!`, interpolation 1 passe, pluriels par langue, test CI exhaustif. UI traduite, CLI/YAML/historique toujours en anglais (sauf bascule temporaire dans `sorta say`).
- **Extension Raycast (`raycast/`)** : invoque `sorta --json ...` pour 3 commandes (`Sort Files`, `Sorted Folders`, `Undo Sorting`), `<Changes>` (sélection `⌘L`, `--only`, toast Undo `⌘Z`), `<Trouble>`. Totalement réutilisable sans modification tant que le contrat CLI `--json` est préservé.

---

## 4. Application desktop (`sorta-app`), vignettes & intégrations OS

### 4.1 Architecture, persistance & IPC
- Thread UI jamais bloqué ; planification 2 étapes (`quick: true` puis rafraîchissement `600 ms`, progression `80 ms`) ; 1 watcher dédié par dossier (`catch_unwind`, erreurs `Missing`/`NotAllowed`/`Other`) ; pool 3 threads LIFO pour vignettes (cache 1 500 entrées, `SMALL = 64 px`, `LARGE = 1400 px`, `is_here()` anti-téléchargement cloud).
- Persistance `~/.sorta/app.json` (écriture atomique, sauvegarde `.damaged`, filtrage champs inconnus) + `program` (découverte par CLI/Raycast) + synchro `<data_dir>/added` toutes les `2 s`.
- Single-instance IPC (`--watch`, `--unwatch`, `--sort`, `--background`).

### 4.2 Inventaire des écrans & workflows UX
| Écran / Feature | Comportement clé | Priorité Blood |
|---|---|---|
| **Sidebar** | Redimensionnable (`180–340 pt`), `All folders`, liste dossiers (drag-reorder, `Alt+↑/↓`, icône/couleur), `History`, `Settings`, indicateurs `Watching`/`Paused`/`Can't watch` | **MVP (P5a)** |
| **Vue dossier** | Liste virtualisée par groupes (`CopiedFolder`, `Move`/`Rename`/`Trash`/`Tag`, `Copies`, `Stays`), cochage lié (`together`), multi-sélection + drag vers dossier cible (`chosen`, `⌘Z`), menu contextuel, `find_bar`, switch watching, bannières `recover`/warnings, toasts `Undo`/`Redo` | **MVP (P5a)** |
| **All folders** | Planification multi-dossiers (`own` + `apart`), recherche & doublons inter-dossiers (`Keep the one in`), `Stop`, Undo groupé (`batch`) | **MVP (P5a)** |
| **Constructeur de règles** | Recherche courte (`ideas.rs`, top 6) + phrase `sorta-words` + complétions `Tab` + chips cliquables (`Popover`) + **scrub numérique** (`STEP = 6 pt`, paliers adaptatifs) + bascule Files/Folders + `All/Any` + 13 actions + `NameField` pilules + renommage inline (`do once`) + aperçu live (`PAGE = 200`) + `Do it once` vs `Save` | **MVP (P5a)** |
| **Gestionnaire Règles & Templates** | `SortableList` drag-and-drop, catch-all fixés en bas, `Never touch` (chips + pickers), autorisation `commands.json` avec échappement bidi, panneau Templates + modale de propagation sélective aux dossiers | **MVP (P5a)** |
| **History** | Jusqu'à 2 000 entrées agrégées par jour/batch, inspection paresseuse, recherche `⌘F` (top 200), `Undo` / `Sort again` par entrée ou fichier, lien direct vers la règle source | **MVP (P5a)** |
| **Barre rapide `⌘K` & fenêtre globale (`Ctrl+Opt/Alt+K`)** | Même moteur `sorta-words`, modes `found` / action, `Keep as a rule`, fenêtre flottante sans bordure `620 pt` (`Glass` macOS), hauteur dynamique, toast + `Undo` post-exécution | **MVP (P5a)** |
| **Settings** | 4 sections (General, Appearance : thème/accent OKLCH/8 langues, Integrations : CLI + skill agent + clic droit, About **sans auto-update**) ; fenêtre dédiée macOS, page scrollable Linux/Win | **MVP (P5a)** |
| **System tray / Menu bar (`Today's arrivals`)** | Icône 5 barres, popover arrivées du jour (condensé dès 10 fichiers, `Undo` au survol, pause watching, drop zone) | **v1 (P5a macOS / P5b Linux)** |
| **Drag & drop OS** | Fichiers triés immédiatement (règles dossier ancêtre ou `inbox`, 1 Undo/drop) ; dossier ouvert en preview uniquement | **v1 (P5a macOS / P5b Linux)** |
| **Vignettes & Aperçu (`Space`)** | macOS `QLThumbnailGenerator` (timeout 8 s) + `QLPreviewPanel` ; Windows `IShellItemImageFactory` ; Linux décodage image ≤ 64 Mo + modale `640×440` | **v1 (P5a/P5b)** |
| **Clic droit OS** | « Sort with Sorta » (`--sort`) : macOS `NSServices` `Info.plist`, Linux Nautilus/Caja/Nemo/Dolphin, Windows `HKCU` | **v1 / P6** |
| **Raccourcis clavier** | 16 commandes `Command::ALL` (`⌘K`, `⌘O`, `⌘↵`, `⌘Z`, `Space`, `⇧⌘M`, `⌘1/2/3`, `⌘[`, `⌘Y`, `⌘F`, `⌘N`, `⌘,`, `⇧⌘B`, `⌘Q`) | **MVP (P5a)** |
| **Onboarding & Practice** | 4 étapes + bac à sable `practice` (11 fichiers factices, 5 tâches guidées) | **Polish (P6)** |
| **Going back in time (`⌘Y`)** | Slider chronologique sur `rewind`, vols cubiques `0.42 s`, étagère dossiers, vue débordement, `Put N files back` + `Redo` | **Polish (P6)** |
| **Animations & Accessibilité** | `Show` (< 1.3 s), `Toy` (physique 6 feuilles), `tray::bounce`, 49 icônes dossier, 5 icônes app, `reduced_motion`, `reduced_transparency`, contraste élevé, échelle de texte | **Polish (P6)** |
