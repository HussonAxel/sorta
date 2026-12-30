# Roadmap — Réécriture de Sorta en Blood (`blood-rewrite`)

Ce document définit la feuille de route d'ingénierie pour réécrire **[Sorta](https://github.com/electr1fy0/sorta)** (base v0.21.0, ~59 350 lignes de Rust) en **[Blood](https://github.com/anomalyco/blood)** (`toolchain: "0.0.28"`) dans le fork **`HussonAxel/sorta`**, avec une sécurité durcie, **objectif de zéro télémétrie**, une vérification formelle du moteur transactionnel et une marge de customisation propre.

Documents compagnons :
- **[Spécification fonctionnelle exhaustive (`FEATURES_SPEC.md`)](./FEATURES_SPEC.md)** — Inventaire complet des fonctionnalités extraites du code source Rust de Sorta (moteur, sécurité/watch, CLI/NLP/agents/Raycast, GUI desktop).
- **[Architecture & cartographie Blood (`BLOOD_ARCHITECTURE.md`)](./BLOOD_ARCHITECTURE.md)** — Découpage `workspace.blood`, matrice de capacités (`caps`/`Grant`), disponibilité réelle des packages Blood v0.0.28, pièges du langage et plan de vérification formelle (`SimFs` + `pkg/verify`).

---

## 1. Charte de sécurité, vie privée et objectifs du fork

### 1.1 Garanties structurelles non négociables
1. **Réseau et télémétrie exclus du prototype Blood** :
   - Aucun membre du workspace (`sorta_words`, `sorta_parsers`, `sorta_core`, `sorta_os`, `sorta_cli`, `sorta_app`) ni aucun `Grant` transitif ne déclare la capacité `.Net`.
   - Blood 0.0.28 refuse de fournir `std.sys.Net` au point d’entrée sans capacité correspondante. Une fonction isolée peut déclarer ce besoin. La CI contrôle aussi les manifestes. Voir [les limites](../../blood/README.md).
   - **Suppressions délibérées par rapport à l'upstream** : retrait complet de `sorta-update`, des sous-commandes CLI `update` / `finish-update`, du thread `sorta-update`, de la section auto-update dans Settings, du compteur d'installations `get.trysorta.app` (`install.sh` / `install.ps1`) et d'Umami (`docs/`). Les mises à jour se font exclusivement via Git / gestionnaire de paquets / builds reproductibles locaux.
2. **Parseurs isolés sur fichiers hostiles (`caps: []`, zéro `needs`, zéro FFI)** :
   - `sorta_words` et `sorta_parsers` (YAML, HTML, OOXML/ODT/EPUB, PDF pur, EXIF, tags audio, GeoNames) n'ont aucune capacité système, aucun FFI et n'acceptent aucun service via `needs { ... }` : uniquement des fonctions pures sur `[u8]` / `str`.
   - Utilisation systématique de `std.SecureMap` et `bsqlite.*_with_key` (SipHash aléatoire) pour toutes les tables indexées par des noms de fichiers ou contenus extraits (protection hash-flooding, conformément à `blood/.github/SECURITY.md`).
3. **Confinement FFI strict (`sorta_os`)** :
   - `allow_ffi: true` n'est pas une sandbox ; tous les appels OS natifs (xattrs, `renameat2`/`renameatx_np`, Corbeille OS, Vision/PDFKit/QuickLook/Tray macOS, portails Linux, COM Windows) sont confinés dans le seul membre `sorta_os` (et les couches `pkg/ui*` de `sorta_app`).
4. **Invariants prouvés formellement (`SimFs` + `pkg/verify`)** :
   - **Anti-écrasement**, **reprise après crash / coupure de courant**, **réversibilité Undo** et **anti-boucle du watcher** vérifiés par model checking exhaustif (`Proof.Proved`), preuves de raffinement (`Spec.refine_out`) et portes de mutation (`verify.breaks`) en CI.
5. **Durcissement des 12 points faibles Linux** relevés dans l'audit du code Rust (voir [`BLOOD_ARCHITECTURE.md` §4.3](./BLOOD_ARCHITECTURE.md#43-durcissement-des-12-faiblesses-linux-du-code-rust-upstream)) :
   - `written_now` corrélé par `(dev, ino)` plutôt que par chemin exact + détection verrous `flock`/`fcntl`.
   - Corbeille FreeDesktop complète (`.Trash/$uid` sticky bit + chemins relatifs au point de montage + rejet des symlinks `files/`/`info/`).
   - Détection `FS_IMMUTABLE_FL` / `FS_APPEND_FL`, `lsetxattr` sans limite fixe 64 KiB, conservation des xattrs après conversion d'images sous Linux, support natif optionnel `user.xdg.tags`.
   - Politique de quarantaine durcie sous Linux : option `trust_folder_configs` / signature locale ou approbation explicite des `.sorta/config` jamais vus (pour compenser l'absence fréquente d'xattr `user.xdg.origin.url` après décompression d'archives).
   - Parseur XML propre (`pkg/xml`) pour `recently-used.xbel` (au lieu du découpage naïf par chaîne).
   - Gestion explicite `ENOSPC` sur `inotify` et avertissement clair à l'utilisateur.
6. **Garde-fous CI pour compilateur Blood pre-alpha** :
   - L'ownership checker de Blood v0.0.28 étant pre-alpha, la CI exécute systématiquement `blood test --guard`, `--asan` et `--tsan`, ainsi que le fuzzing `std.Tape` sur tous les parseurs.

---

## 2. Architecture cible du workspace Blood

```mermaid
flowchart TD
    subgraph Pure["Couche pure — caps: [] • zéro FFI • zéro needs"]
        SW["sorta_words\n(Unicode NFC/NFKC, NLP déterministe 8 langues,\nauto-complétion, chips Part)"]
        SP["sorta_parsers\n(YAML R/W, regex, OOXML/ODT/EPUB, HTML,\nPDF /Info, EXIF/IFD, Audio tags, GeoNames)"]
    end

    subgraph Core["Cœur transactionnel — caps: [.Clock, .Fs, .Random, .Stdio] • zéro FFI"]
        SC["sorta_core\n(Règles, conditions, compilation point fixe,\nrenommage, doublons, liés, garde-fous,\njournal bsqlite WAL+FULL, Undo/Rewind/Recover)"]
    end

    subgraph OS["Couche OS isolée — caps: [.Clock, .Env, .Fs, .Process] • FFI confiné"]
        SO["sorta_os\n(WatchSource sur pkg/watch, pkg/walk,\nrename_noreplace, xattrs, Trash OS,\nOCR Vision/Tesseract/WinRT, PDFKit/pdftotext,\nconvert HEIC/EXIF, Tray/Drop/Portal)"]
    end

    subgraph Fronts["Frontends feuilles — zéro .Net"]
        CLI["sorta_cli\n(17 commandes, --json agents IA & Raycast,\nskill/guide, mode interactif pkg/tui)"]
        APP["sorta_app\n(GUI native pkg/ui + ui.app + ui.desktop,\nmacOS prioritaire puis Linux/Windows)"]
    end

    SP --> SW
    SC --> SP
    SC --> SW
    CLI --> SC
    CLI --> SO
    APP --> SC
    APP --> SO
```

### Décision structurante sur les plateformes & l'UI
L'audit de `blood-ref/` révèle deux faits majeurs qui guident l'ordonnancement de la roadmap :
1. **CLI + TUI (`pkg/tui`) sont immédiatement cross-platform et 100 % pur Blood (zéro GPU, zéro C)** : livrer `sorta_cli` (avec parité `--json` pour les agents IA et Raycast) + une TUI interactive complète en Phase 3–4 donne très tôt un outil quotidien ultra-rapide et auditable sous Linux et macOS.
2. **`pkg/ui` est mûr sur macOS mais encore lacunaire sur Linux et expérimental sur Windows** :
   - Sur **macOS** (Apple Silicon, macOS 15+), `pkg/ui` + `ui.desktop` + `pkg/objc` couvrent presque tout (manquent uniquement File Drop, System Tray et Quick Look, tous implémentables via `pkg/objc` + `blood_mac_nswindow`).
   - Sur **Linux**, `pkg/ui/desktop` est un stub à 100 % (`Unsupported`), `CAP_FILE_DROP` et System Tray sont absents, pas d'a11y ni de hotkeys globaux, et le build exige Clang 19+ / Vulkan / `wgpu-native` v29 (192 MiB réservés par défaut).
   - **Stratégie** : bâtir la GUI `sorta_app` d'abord en MVP sur macOS (et en tests headless `ui.FakeShell` sur Linux), puis ajouter la couche desktop Linux (`xdg-desktop-portal` + shim Wayland/XCB + StatusNotifierItem) en Phase 5b, et activer Windows une fois Blood `0.x` stabilisé sur Win32/D3D12.

---

## 3. Feuille de route par phases

```mermaid
flowchart LR
    P0["Phase 0\nBootstrap, Caps & CI"] --> P1["Phase 1\nFondations pures\nsorta_words + sorta_parsers"]
    P1 --> P2["Phase 2\nCœur transactionnel\nsorta_core + preuves pkg/verify"]
    P2 --> P3["Phase 3\nCLI paritaire, Agents IA,\nNLP 8 langues & i18n"]
    P3 --> P4["Phase 4\nWatch temps réel, OCR,\nConversion & TUI"]
    P4 --> P5["Phase 5\nGUI Desktop sorta_app\n(macOS MVP -> Linux -> Win)"]
    P5 --> P6["Phase 6\nPolish UX & Extensions\nhybrides (style organize)"]
```

### Phase 0 — Bootstrap workspace, politique de capacités & CI (Semaine 1)
**Objectif** : socle Blood compilable, preuve automatique zéro-`.Net` et harnais qualité.

- [ ] Installer Blood `v0.0.28` en local et épingler `toolchain: "0.0.28"` dans `workspace.blood` + `package.lock`.
- [ ] Créer le squelette des 6 membres (`sorta_words`, `sorta_parsers`, `sorta_core`, `sorta_os`, `sorta_cli`, `sorta_app`) avec **déclaration explicite de `caps`** sur chaque `package.blood` (zéro omission) et `grants` centralisés dans `workspace.blood`.
- [ ] Supprimer du périmètre Blood tout composant réseau/télémétrie (`sorta-update`, `get.trysorta.app`, Umami) et documenter la politique `SECURITY.md` du fork.
- [ ] Mettre en place le pipeline CI (GitHub Actions Linux + macOS Apple Silicon) :
  - `blood check` + test de non-régression vérifiant l'absence totale de `.Net` dans tous les `package.blood` et `workspace.blood`.
  - `blood test`, `blood test --guard`, `blood test --asan`, `blood test --tsan`.
  - Vérification d'intégrité i18n (portage du test `every_language_has_every_line`).
- [ ] Copier et versionner les assets de référence réutilisables sans modification : `places.bin` (GeoNames 1,29 Mo), `lang/*.json` (7 fichiers × 1 169 clés), `default_config.yaml`, fixtures de test.

**Critère de sortie (Gate 0)** : `blood check` et `blood test --guard` passent à vert ; tentative d'ajouter `.Net` échoue à la compilation.

---

### Phase 1 — Fondations pures : `sorta_words` (base) & `sorta_parsers` (Semaines 2–4)
**Objectif** : 100 % des parseurs de règles, de documents, de métadonnées et du moteur de nommage en **pur Blood `caps: []`**, fuzzés via `std.Tape`.

- [ ] **Configuration YAML (`sorta_parsers/yaml_rules`)** :
  - Parser les 37 champs `YamlRule` + `top_rule_wins` + `ignore` via `pkg/yaml` (détection champs inconnus, garde anti-élargissement sur `trash: true`, format shorthand legacy v0.7.0).
  - Écrire le **sérialiseur YAML pur Blood** (`pkg/yaml` étant en lecture seule et supprimant les commentaires) avec mode préservation de commentaires/backup `.backup`.
  - Implémenter `Config::arrange`, `priority: -1` (`off`), règles catch-all (`movable()`), `Rule::checked()` (toutes les incompatibilités), et `templates` (`By type`, `By month`).
- [ ] **Normalisation & nommage (`sorta_words/norm` + `sorta_core/names`)** :
  - Normalisation NFC/NFKC/graphèmes sur `std.text` (Unicode 18.0.0), fonction `squash`, `collision_key` (case-folding + NFD), validation chemins (`paths::validate`, noms réservés Windows, `LONGEST = 255`).
  - Pipeline de renommage exact : `clean` (`COPY_OF`, `LEFTOVER`, `VERSION`, `is_a_kind_of_copy`, reformatage 5 formats de dates) → `replace` (littéral NFC/NFD + `pkg/regex` anti-ReDoS) → `pattern` (18 blocs + `{after:WORDS}` + `{a|b}` fallbacks + `{number:N}`) → `case` (7 casses + exceptions `YYYY-MM-DD`, `Mc*`, `iPhone`, `Q&A`).
  - Détection d'idempotence (`Shape::strict`, `surely_made`, `has_named`).
- [ ] **Extracteurs de contenu purs (`sorta_parsers/doc`)** :
  - Texte brut (UTF-16 LE/BE BOM, UTF-8, fallback Windows-1252, limite 500 Ko).
  - HTML : tokenizer pur Blood (skip `<script>`/`<style>`/commentaires, sauts de ligne blocs) + `pkg/html.decode_entities` (2 231 entités WHATWG).
  - Office & EPUB sur `pkg/zip` + `pkg/xml` (anti-XXE, anti-zip-bomb, plafond 2 Mo/entrée, 20 entrées max, tri `(len, nom)`) : `docx`, `xlsx`, `pptx`, `odt`, `ods`, `odp`, `epub`.
  - PDF pur (`pkg/pdf`) : extraction métadonnées `/Info` (`title` filtré, `author`, `created`) + fast-path texte ASCII + détection `has_pictures()` (`XObject`/`BI`) pour déclencher le fallback OS/OCR.
- [ ] **Métadonnées médias & géolocalisation pures (`sorta_parsers/meta`)** :
  - Parseur **EXIF/IFD** pur Blood (JPEG `APP1`, TIFF IFD, WebP `EXIF`) : `DateTimeOriginal`/`CreateDate`, `Model`, `Orientation`, coordonnées GPS ; + parseur box ISO BMFF (`meta`/`iinf`/`iloc`/`idat`) pour EXIF dans HEIC/MP4/MOV (`mvhd`/`udta`/`meta`).
  - Parseur **tags audio** pur Blood (`ID3v2`/`ID3v1`, FLAC `VORBIS_COMMENT`, Ogg, MP4 `ilst`) : `artist`, `album_artist`, `album`, `title`, `track`, `year`.
  - Lecture binaire de `places.bin` (décompression zlib `std.compress`, layout colonnaire `i16`/`i16`/`u8`, lookup équirectangulaire `MAX_KM = 50.0` avec `distance - radius_km`).
- [ ] **Tests & Fuzzing Phase 1** :
  - Fuzzing `std.Tape` (`blood test --fuzz`) sur tous les parseurs (zéro trap `utf8_boundary` / `integer_overflow` / `bounds_check`).
  - Property-based testing : idempotence de `clean`, `case`, `pattern`, `collision_key`, round-trip YAML.

**Critère de sortie (Gate 1)** : parité 100 % sur les suites de tests unitaires `names/tests.rs` et `config.rs` portées en Blood ; zéro crash sur 5 min de fuzzing par parseur.

---

### Phase 2 — Cœur transactionnel, sûreté & vérification formelle (`sorta_core` + `sorta_os` base) (Semaines 5–8)
**Objectif** : moteur de planification, d'exécution transactionnelle, d'Undo/Rewind/Recover et de garde-fous, **prouvé formellement** sur `MemFs` / `SimFs` / `pkg/verify`.

- [ ] **Primitives FS sûres (`sorta_os/fs`)** :
  - `rename_noreplace` : pur Blood `link_os` + `remove_os` (fichiers réguliers même volume) + FFI `renameat2(RENAME_NOREPLACE)` / `renameatx_np(RENAME_EXCL)` / `MoveFileExW(..., 0)` + fallback placeholder exclusif FAT/réseau.
  - Déplacement cross-device atomique vérifié (`.sorta-moving-*` → `fsync` + `rename_noreplace` → `sync_dir` → `.sorta-source-*` → comparaison octet-par-octet → suppression).
  - Corbeille OS (`sorta_os/trash`) : Linux pur Blood FreeDesktop **durci** (`.Trash/$uid` sticky bit + `.Trash-$uid`, chemins relatifs au point de montage, anti-symlink) ; macOS via `pkg/objc` (`NSFileManager trashItemAtURL`) ; Windows via FFI `IFileOperation` (ultérieur).
  - Primitives métadonnées OS : `xattr` FFI (`lgetxattr`/`lsetxattr`/`llistxattr` dynamique), `downloaded_from` & `is_download`, `date_lastused` (macOS xattr, Linux `recently-used.xbel` via `pkg/xml`), `written_now` Linux par `(dev, ino)` + détection `flock`/`FS_IMMUTABLE_FL`.
- [ ] **Garde-fous & scan (`sorta_core/guard`, `ignore`, `scan`, `linked`, `together`)** :
  - Portage intégral de `system_folder`, `places::Trusted` (21 chemins `AT_HOME` + `.git`), `protected_folder` (6 VCS, 7 layouts, 28 manifests, 29 signs, 25 code exts, 18 work endings, 17 work files, 44 packages, 19 `PERSONAL`).
  - `Ignore` hiérarchique (`never_touch` → built-in → `config.ignore` → `.gitignore` → `.sortaignore` → `.sorta/ignore` → `<data_dir>/ignore`), 19 suffixes `UNFINISHED`, 8 globs `IN_USE`, 19 housekeeping.
  - **Durcissement quarantaine Linux** : en plus de `user.xdg.origin.url`, registre de confiance des `<root>/.sorta/config` (un nouveau config local découvert dans un dossier téléchargé ou inconnu requiert validation explicite avant activation automatique).
  - Compagnons solidaires (`together.rs` : 7 familles, exception `RAW` sur `Trash`) et fichiers immobilisés (`linked.rs` : pages web `HTML + _files`, références `.m3u/.m3u8/.html/.cue`, symlinks).
  - Conditions fichiers & dossiers (`conditions.rs`, `folders.rs` avec `survey` digest SHA-256 et plafond `100_000`).
- [ ] **Doublons prudents (`sorta_core/duplicates`, `across`)** :
  - Pipeline 3 passes : taille → 8 KiB probe → SHA-256 complet avec cache `bsqlite` (re-hash systématique avant `apply`).
  - Heuristique `optional: true/false` (`copy_marks`, `Series`, 62 extensions `read_by_name`, `needed`), dossiers dupliqués `FolderCopy`, comparaison multi-dossiers `Across`.
- [ ] **Moteur transactionnel & stockage `bsqlite` (`sorta_core/compile`, `transactions`, `previews`, `rewind`)** :
  - Compilateur à point fixe (`number_taken` + `compile`, `op_<sha256[..16]>`, propagation des rejets par groupe lié).
  - Previews tokenisés (32 hex SHA-256, TTL 24 h) + Review Token (16 hex).
  - **Journal transactionnel SQLite (`pkg/bsqlite` + `pkg/sql`)** : remplacer les milliers de fichiers JSON par une base ACID (`PRAGMA journal_mode = WAL`, `PRAGMA synchronous = FULL`, `PRAGMA fullfsync = ON`, checkpoint périodique avant le plafond de 262 144 frames WAL), + import lecture seule de l'historique JSON/legacy existant de Sorta.
  - Verrou global `Fs.Lock`, `turns()`, staging `.sorta/staging/<id>/<n>`, double encadrement anti-TOCTOU, actions `move`/`trash`/`compress` (`pkg/zip` vérifié SHA-256)/`stay`/`copy_to`/`add_tag`/`remove_tag`/`run` (`commands.json` allowlist stricte + `0o600` stderr + timeout 300 s + kill process group).
  - `Undo` (partiel ou par lot, corbeille/zip/copie/conversion/tags), `Redo`, `Recover` / `Dismiss`, et `Rewind` en mémoire (`Disk` virtuel).
- [ ] **Vérification formelle & tests de crash (`pkg/verify` + `std.sim.SimFs`)** :
  - Modèle formel `anti-écrasement` (`Spec.explore` + `Spec.refine_out` sur `MemFs`) -> `Proof.Proved`.
  - Modèle formel `Undo / Recover` sous crash à chaque étape (`Spec.explore(.{ deadlock: true })` + `Spec.liveness` `LeadsTo`).
  - Tests `std.sim.SimFs` avec injection `EIO`, `ENOSPC`, `subsector_tear` et `sim_fs_crash` aléatoires sur transactions + `bsqlite`.
  - Mutation gates `verify.breaks` en CI (vérifiant qu'un `Fs.rename` écrasant ou un oubli de `fsync` est immédiatement attrapé).

**Critère de sortie (Gate 2)** : toutes les preuves `pkg/verify` à `Proof.Proved`, 0 perte de fichier sur 10 000 crashs `SimFs`, mutation gates vertes.

---

### Phase 3 — CLI paritaire, Agents IA, NLP déterministe (`sorta_words`) & i18n (Semaines 9–11)
**Objectif** : binaire `sorta` utilisable en production en CLI, compatible avec les agents IA et l'extension Raycast existante sans modifier une ligne de TypeScript.

- [ ] **CLI complète (`sorta_cli` sur `std.cli`)** :
  - 17 sous-commandes : `sort`, `do`, `say`, `move`, `apply`, `undo`, `history`, `rules` (12 sous-commandes), `templates` (5 sous-commandes), `watch`, `unwatch`, `large`, `why`, `recover`, `guide`, `skill`, `version` *(exclusion volontaire de `update` et `finish-update`)*.
  - 4 flags globaux (`--json`, `--yes`/`-y`, `--dry-run`, `--anyway`) + les 44 flags partagés `Which + What` + `--without` (44 variantes `Part`).
  - Modes interactif TTY vs non-interactif, échappement terminal anti-bidi/contrôle, codes de sortie `0`/`1`/`2`.
  - **Parité stricte du contrat `--json`** : enveloppe `{"ok": true, "result": ...}` / `{"ok": false, "error": {...}}`, compatibilité vérifiée par la suite de tests `crates/sorta-cli/tests/cli.rs` et par l'extension `raycast/`.
  - `sorta skill` + `sorta guide` mis à jour (documentant les garanties zéro-réseau Blood et l'absence de `sorta update`).
- [ ] **Parseur de langage naturel déterministe (`sorta_words/sentence`, `ask`, `spots`, `once`)** :
  - Portage complet de la grammaire à 47 `Tag`, 5 `Value`, 27 `Ask`, `Split`, `Parts` (17 variantes `What`), auto-complétion `unfinished` (`Folder`/`Site`/`Tag`), mode recherche seule (`finds`) vs action.
  - Les 8 lexiques (`en`, `es`, `de`, `fr`, `pt`, `hi`, `ja`, `zh`) + bilinguisme simultané avec l'anglais, guillemets multilingues, CJK/Devanagari, zéro-devinette (`unknown`), refus des dates vagues avec Corbeille et mélanges ET/OU.
  - Résolution `Spots` (`in`, `to`, `except`, dossiers sidebar + 2 000 sous-dossiers).
- [ ] **Internationalisation (`sorta_core/i18n`)** :
  - Chargement des 7 fichiers JSON (1 169 clés, suffixes `##contexte`), interpolation une passe anti-ré-interpolation, règles de pluriel par langue, formatage des nombres.
  - Séparation stricte : CLI / YAML / historique toujours en anglais (bascule temporaire uniquement dans `sorta say` pendant le parsing).

**Critère de sortie (Gate 3)** : parité de contrat `--json` validée contre la suite CLI de référence + `raycast/test/words.test.ts` + tests NLP 8 langues (`sentence/tests.rs`).

---

### Phase 4 — Surveillance temps réel, OCR, PDF complet, Conversion & TUI (Semaines 12–14)
**Objectif** : autonomie complète en arrière-plan (démon watch), extraction contenu/OCR complète et interface terminal interactive (`pkg/tui`) idéale pour Linux et les power users.

- [ ] **Surveillance temps réel (`sorta_os/watch` + `sorta_core/watch`)** :
  - Service abstrait `WatchSource` avec `layer Live` (sur `pkg/watch` pur Blood : FSEvents / inotify+epoll / ReadDirectoryChangesExW) et `layer Fake` (tests).
  - Fallback polling réseau (15 s / 3 s), debounce (`settle = 5 s`, `settle_whole = 1 s`, `settle_grown = 30 s`), détection `yt-dlp` / incomplets, backoff exponentiel plafonné à 10 min, batching (`20` fichiers / `30 s`), exclusion des fichiers ouverts en écriture, réveil programmé pour règles d'âge (`Draft::due`).
  - Anti-boucle complet (`was_moved`, `came_back`, `came_from` / `was_in` ping-pong inter-dossiers).
  - **Preuve formelle `pkg/verify`** : model checking de sûreté + liveness (`Property.Eventually` quiescence) + `ReachTracker` (`self_event_suppressed`, `overflow_rescan_recovered`).
  - Mode démon standalone `sorta daemon` (pour Linux `systemd --user` / macOS `launchd` sans avoir besoin de lancer une GUI).
- [ ] **Extraction PDF complète & OCR local (`sorta_os/read`)** :
  - **macOS** : `PDFKit` (`PDFDocument`/`PDFPage.string`) + `Vision.framework` (`VNRecognizeTextRequest` Accurate 12 s → Fast 15 s) via `pkg/objc`.
  - **Linux** : `pdftotext` (avec `timeout_ns` + environnement minimal) pour les PDF Type0/CMap non supportés par `pkg/pdf`, et `pdftoppm -r 200 -png` + `tesseract` (`OMP_THREAD_LIMIT=1`, timeout 60 s, plafond 256 MiB) ; prévoir en v2 un décodeur `ToUnicode`/CMap pur Blood dans `sorta_parsers`.
  - **Windows** : `Windows.Data.Pdf` + `Windows.Media.Ocr` (ou `tesseract` en repli).
- [ ] **Conversion d'images (`sorta_os/convert`)** :
  - Formats standard (`jpg`/`png`/`webp`/`tiff`/`bmp`) en pur Blood via `pkg/image` + réinjection EXIF/ICC + préservation xattrs sur **tous les OS** (corrige la perte xattr Linux de l'upstream).
  - Détection images animées/multi-pages (`acTL`, `WEBPVP8X`, TIFF IFD > 1).
  - HEIC/HEIF : macOS `/usr/bin/sips` ou `ImageIO` (`pkg/objc`) ; Linux `heif-dec` / `heif-convert` / `magick` (ou FFI `libheif`) ; Windows `BitmapDecoder`.
- [ ] **Interface TUI first-class (`sorta_cli --tui` sur `pkg/tui`)** :
  - Navigation dossiers sidebar, prévisualisation virtualisée `tui.VList` avec cochage individuel/groupe, barre `say` interactive avec chips, vue règles + `why`, historique + `Undo` + `Rewind` texte, statut `watch`.
  - Testée intégralement en mémoire via `tui.TestApp`.

**Critère de sortie (Gate 4)** : démon watch + CLI + TUI complets, OCR + conversion fonctionnels sur Linux & macOS, preuve `pkg/verify` anti-boucle à `Proof.Proved`.

---

### Phase 5 — Application Desktop Native (`sorta_app` sur `pkg/ui`) (Semaines 15–20)
**Objectif** : application graphique native réactive, testée headless (`ui.FakeShell`), livrée d'abord en **MVP macOS** puis étendue à **Linux** et **Windows**.

#### Phase 5a — Socle `sorta_app` & MVP macOS (Semaines 15–18)
- [ ] **Architecture UI & IPC** :
  - Modèle ELM `draw(state, mut v)` / `on(mut state, move msg, mut cmds)` sur `pkg/ui` + `ui.app.Runner` (`QuitPolicy.Explicit`, `Shell.fd` réveillé sans polling par le watcher).
  - Planification 2 étapes (`quick: true` puis rafraîchissement toutes les `600 ms`), pool vignettes (`image.LodCache` + `QuickLookThumbnailing` via `pkg/objc`), persistance `app.json` résiliente, single-instance IPC (`--watch`, `--unwatch`, `--sort`, `--background`, synchro fichier `added`).
- [ ] **Écrans MVP** :
  - Sidebar redimensionnable (dossiers, `All folders`, `History`, `Settings`, statuts watching, réordonnancement).
  - **Vue dossier** : liste virtualisée `v.list` par groupes de destination, cochage lié (`together`), multi-sélection + menu `Move to`, barre `find_bar`, switch watching, barre progression + `Stop`, bannières `recover`/warnings, toasts `Undo`/`Redo`.
  - **All folders** : tri multi-dossiers, `apart()`, doublons inter-dossiers (`Keep the one in`), Undo groupé.
  - **Constructeur de règles** : saisie `ideas` + phrase `sorta_words`, coloration segments, complétions `Tab`, chips cliquables (`Popover`), **scrub numérique** (`ResizeEw`), bascule Files/Folders, `All/Any`, 13 actions, `NameField` pilules, aperçu temps réel, `Do it once` vs `Save`.
  - **Gestionnaire de règles & templates** : drag-reorder, `Never touch`, validation des commandes `--run` non autorisées, panneau Templates avec modale de propagation aux dossiers.
  - **History** : agrégation jour/batch, inspection paresseuse, recherche `⌘F`, `Undo` / `Sort again`, lien vers la règle source.
  - **Barre rapide `⌘K` & fenêtre globale (`Ctrl+Opt+K`)** : `Window.register_hotkey` (déjà natif macOS dans `pkg/ui`) + `FloatingPanel` + `SystemMaterial::Glass`.
  - **Settings** : General, Appearance (thème, accent OKLCH, 8 langues), Integrations (CLI + prompt agent), About (**zéro auto-update**).
- [ ] **Shims macOS dans `sorta_os` (`pkg/objc` + `blood_mac_nswindow`)** :
  - `NSStatusBar` (Menu bar + popover `Today's arrivals` + pause watching).
  - `NSDraggingDestination` (File Drag & Drop fenêtre et icône menu bar).
  - `QLPreviewPanel` (`Space` Quick Look natif) + `NSServices` (`Sort with Sorta`).

#### Phase 5b — Portage Desktop Linux & Préparation Windows (Semaines 19–20)
- [ ] **Backend desktop Linux dans `sorta_os`** (palliative au `desktop_stub.c` de `pkg/ui/desktop`) :
  - `xdg-desktop-portal` (D-Bus) avec fallback `zenity`/`xdg-open` pour `open_files`, `save_file`, `reveal_file`, `open_url`, notifications, et raccourci global (`GlobalShortcuts` portal).
  - System tray `StatusNotifierItem` (D-Bus) + `Today's arrivals`.
  - Menu clic droit Linux (Nautilus, Caja, Nemo, Dolphin) + aperçu modale `LARGE = 1400 px` sur `Space`.
  - Documentation & script de build `wgpu-native` v29 avec `MemoryHints::MemoryUsage` (réduit l'empreinte VRAM de 192 MiB à 12 MiB).
- [ ] **Windows** : activer les shims COM (`IFileOperation`, `IShellItemImageFactory`, `Shell_NotifyIcon`, registre HKCU) dès que le backend `pkg/ui` Windows et `bsqlite` multi-processus quittent le statut expérimental dans Blood.

**Critère de sortie (Gate 5)** : tests UI headless (`ui.FakeShell`) sur tous les écrans MVP + build macOS Apple Silicon fonctionnel + parité fonctionnelle Linux (GUI ou TUI).

---

### Phase 6 — Polish UX & Customisations propres au fork (Semaines 21+)
**Objectif** : finitions visuelles de Sorta + fonctionnalités sur-mesure combinant le meilleur de `sorta` et d'`organize`.

#### 6.1 Polish UX issu de Sorta
- [ ] Onboarding 4 étapes + mode **Practice** isolé (11 fichiers factices, 5 tâches guidées).
- [ ] **Going back in time (`⌘Y`)** : slider chronologique visuel avec animations cubiques (`FLIGHT = 0.42 s`), étagère de dossiers et vue débordement.
- [ ] Micro-animations (`Show` post-tri/undo, jouet physique `Toy`, rebond icône tray), sélecteur de 49 icônes de dossiers, 5 variantes d'icône app, accessibilité complète (`reduced_motion`, `reduced_transparency`, contraste élevé).

#### 6.2 Customisations « Fork Perso » (synergie `organize` + Blood)
- [ ] **Filtres EXIF / Audio / Dimensions en conditions** (pas seulement en renommage) : ex. `camera: Sony`, `year: 2024`, `artist: ...`, `has_gps: true`, `min_resolution: 4K`.
- [ ] **Filtre MIME magique (octets)** : détection du vrai type de fichier indépendamment de l'extension (pur Blood dans `sorta_parsers`, `caps: []`).
- [ ] **Regex avec groupes nommés sur le contenu texte** (`text_regex: "Facture (?P<num>\\d+)"`) réutilisables en blocs `{match:num}` dans `rename` et `folder`.
- [ ] **Profils / tags de règles (`--tags`, `--skip-tags`) & chaînage optionnel** : permettre explicitement sur une règle `continue: true` (désactivé par défaut pour préserver la simplicité `top_rule_wins`).
- [ ] **Tags XDG natifs sous Linux (`user.xdg.tags`)** : activer `--tag` / `--add-tag` / `--remove-tag` sous Linux (compatibles KDE Dolphin / Baloo).
- [ ] **Indexation FTS5 optionnelle (`bsqlite`)** : recherche plein texte instantanée dans l'historique et le cache OCR/documents (100 % local, indexé en SQLite pur Blood).

---

## 4. Matrice de parité des fonctionnalités (Sorta Rust → Sorta Blood)

| Domaine | Fonctionnalité | Module Blood cible | Statut brique Blood | Priorité | Phase |
|---|---|---|---|---|---|
| **Sécurité & Privacité** | Zéro télémétrie & zéro `.Net` compilateur | `workspace.blood` (`caps`) | Prêt (natif) | **Critique** | P0 |
| **Sécurité & Privacité** | Suppression `sorta-update` / `get.trysorta.app` / Umami | — (retiré) | N/A | **Critique** | P0 |
| **Sécurité & Privacité** | Parseurs sandboxés `caps: []`, zéro `needs`/`FFI` | `sorta_parsers`, `sorta_words` | Prêt (natif) | **Critique** | P1 |
| **Sécurité & Privacité** | Allowlist `commands.json` + quar. durcie Linux | `sorta_core`, `sorta_os` | À écrire | **Critique** | P2 |
| **Sécurité & Privacité** | Vérification formelle (`SimFs` + `pkg/verify`) | `sorta_core` (tests) | Prêt (natif) | **Critique** | P2 / P4 |
| **Règles & Config** | 37 champs YAML + shorthand v0.7 + `top_rule_wins` | `sorta_parsers` | Partiel (serializer à écrire) | **MVP** | P1 |
| **Règles & Config** | Templates (`By type`, `By month`, propagation) | `sorta_core`, `sorta_app` | Prêt | **MVP** | P1 / P5 |
| **Conditions** | Nom, ext, 6 `KINDS`, regex, taille, âge, `not`/`any`/`all_of` | `sorta_core` | Prêt (`pkg/regex`, `pkg/time`) | **MVP** | P1–P2 |
| **Conditions** | Dossiers (`fit: folders`, `mostly`, `only_has`, `empty`…) | `sorta_core` | Prêt (`pkg/walk`) | **MVP** | P2 |
| **Conditions** | `from` (origine web), `unused_for` (OS), `tag` (macOS + Linux XDG) | `sorta_os` | Absent (FFI xattr + `pkg/xml`) | **v1** | P2 |
| **Conditions** | `text` sur TXT/HTML/Office/EPUB/PDF + OCR | `sorta_parsers`, `sorta_os` | Partiel (PDF CMap/OCR OS) | **v1** | P1 / P4 |
| **Conditions** | Doublons prudents (`--extra-copy`, `FolderCopy`, `Across`) | `sorta_core` | Prêt (`std.crypto.sha256`, `bsqlite`) | **MVP** | P2 |
| **Actions** | `move` (daté + externe + cross-device), `trash`, `stay` | `sorta_core`, `sorta_os` | Partiel (`rename_noreplace`, Trash) | **MVP** | P2 |
| **Actions** | `compress` (zip vérifié SHA-256), `copy_to`, `run` | `sorta_core`, `sorta_os` | Prêt (`pkg/zip`, `std.sys.Process`) | **MVP** | P2 |
| **Actions** | `convert jpg\|png` (EXIF/ICC + HEIC) | `sorta_os` | Partiel (`pkg/image` + `sips`/`heif-dec`) | **v1** | P4 |
| **Actions** | `add_tag` / `remove_tag` | `sorta_os` | Absent (`pkg/objc` / xattr Linux) | **v1** | P2 |
| **Renommage** | Pipeline `clean -> replace -> pattern -> case` + idempotence | `sorta_core`, `sorta_words` | Prêt (`std.text`, `pkg/regex`) | **MVP** | P1 |
| **Renommage** | Métadonnées EXIF, audio, PDF + GeoNames `places.bin` | `sorta_parsers` | Partiel (EXIF & audio à écrire) | **v1** | P1 |
| **Renommage** | `{found date}` & `{after:WORDS}` | `sorta_core` | Prêt | **v1** | P1 / P4 |
| **Sûreté & Undo** | Plan, anti-TOCTOU, journal ACID (`bsqlite`), `Undo`/`Redo`/`Recover` | `sorta_core` | Prêt (`pkg/bsqlite`, `Fs.Lock`) | **MVP** | P2 |
| **Sûreté & Undo** | `Rewind` (curseur mémoire) | `sorta_core` | Prêt | **v1** | P2 / P6 |
| **Sûreté & Undo** | Garde-fous (`guard`, `ignore`, `Trusted`), fichiers liés (`together`/`linked`) | `sorta_core` | Prêt | **MVP** | P2 |
| **CLI & Agents IA** | 17 sous-commandes, 44 flags, contrat `--json`, `skill`/`guide`, Raycast | `sorta_cli` | Prêt (`std.cli`) | **MVP** | P3 |
| **NLP & i18n** | Parseur `sorta-words` sans LLM (8 langues + EN), chips `Part`, `i18n` | `sorta_words`, `sorta_core` | Prêt (`std.text`) | **v1** | P3 |
| **Surveillance** | `watch` temps réel + polling + debounce + anti-boucle + démon | `sorta_os`, `sorta_core` | Prêt (`pkg/watch`) | **v1** | P4 |
| **TUI** | Interface terminal interactive complète | `sorta_cli` | Prêt (`pkg/tui`) | **v1** | P4 |
| **GUI Desktop** | App native (`Folder`, `All`, `Builder`, `Rules`, `History`, `⌘K`, `Settings`) | `sorta_app` | Prêt macOS / Partiel Linux | **v1 (macOS) / v2 (Linux)** | P5 |
| **Intégrations OS** | Tray/Menu bar, File Drop, Quick Look, clic droit OS | `sorta_os`, `sorta_app` | Absent de `pkg/ui` (shims OS) | **v1 (macOS) / v2 (Linux)** | P5 |
| **Polish UX** | Practice mode, `⌘Y` scène animée, `Show`/`Toy`, icônes app | `sorta_app` | Prêt (`motion`, `ui`) | **Nice-to-have** | P6 |
| **Fork Custom** | Filtres EXIF/Audio/MIME, regex contenu nommée, chaînage, FTS5 | `sorta_parsers`, `sorta_core` | Prêt | **Custom** | P6 |

---

## 5. Registre des risques et points de décision (Go / No-Go)

| Risque | Sévérité | Origine vérifiée (`blood-ref/`) | Mitigation concrète |
|---|---|---|---|
| **Ruptures d'API Blood `0.x`** | Élevée | Pre-alpha, aucune rétrocompatibilité avant 1.0 | Épingler `toolchain: "0.0.28"` + `package.lock` ; n'upgrader qu'à la frontière de phase avec `blood rewrite`. |
| **Gaps de l'ownership checker** | Élevée | `.github/SECURITY.md` | CI obligatoire avec `blood test --guard`, `--asan`, `--tsan` ; zéro `std.Unsafe` hors `sorta_os`. |
| **`pkg/pdf` échoue sur les vrais PDF** | Élevée | `pkg/pdf/text.blood` (`Unsupported` sur Type0/ToUnicode) | Fast-path `pkg/pdf` + `/Info` en P1 ; `PDFKit` (`pkg/objc`) sur macOS et `pdftotext` borné sur Linux dès P4 ; parseur CMap pur Blood en option. |
| **`pkg/ui` Linux incomplet & lourd** | Élevée | `pkg/ui/desktop/desktop_stub.c`, `wgpu-native` v29 (192 MiB) | `sorta_cli` + `pkg/tui` comme expérience Linux principale en P3–P4 ; GUI macOS prioritaire en P5a ; portails Linux + build `wgpu-native` custom en P5b. |
| **Absence de File Drop & Tray dans `pkg/ui`** | Moyenne | `CAP_FILE_DROP` `Reserved`, aucun `NSStatusBar` | Shims natifs confinés dans `sorta_os` via `pkg/objc` + `blood_mac_nswindow` (macOS) et D-Bus/Wayland (Linux). |
| **`pkg/objc` échoue sous `blood check` global** | Faible | `pkg/objc/README.md` (7 helpers `class_builder.blood`) | Isoler `objc` exclusivement dans `sorta_os` ; lancer `blood build` ou `blood check <entry>` en CI macOS. |
| **Support Windows expérimental** | Moyenne | `README.md`, `bsqlite` verrou exclusif Windows | Traiter Windows en tier-2 tant que Blood `0.x` est expérimental ; garder les abstractions `sorta_os` propres pour l'activer ultérieurement. |
| **Plafond WAL `bsqlite` (262 144 frames)** | Moyenne | `pkg/bsqlite` | Exécuter `PRAGMA synchronous = FULL` + `wal_checkpoint(FULL)` périodique après lots importants. |
