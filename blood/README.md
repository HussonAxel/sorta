# Sorta en Blood

[Parité fonctionnelle avec Sorta Rust](PARITY.md)

Ce prototype Linux x86-64 prévisualise le tri de noms fournis ou de fichiers présents dans un dossier. Il accepte une extension et un dossier ou une configuration YAML sur l’entrée standard. Les noms cachés, chemins et caractères de contrôle ASCII sont ignorés avec un diagnostic.

Depuis ce dossier, avec [Blood 0.0.28](https://github.com/anomalyco/blood/releases/tag/v0.0.28) dans le PATH, exécuter

```sh
python3 ../scripts/blood_policy.py
blood pkg fetch --frozen
blood check --offline
blood lint
blood test --offline --guard
blood build --offline --dev sorta_cli.main -o /tmp/sorta-preview
python3 ../scripts/blood_preview.py /tmp/sorta-preview
/tmp/sorta-preview pdf Docs facture.PDF note.txt
```

```text
MOVE facture.PDF -> Docs/facture.PDF
KEEP note.txt
```

## Prévisualiser un dossier

Depuis ce dossier, lancer le binaire compilé avec la configuration Rust ou une règle de taille.

```sh
/tmp/sorta-preview --scan "$HOME/Downloads" < ../crates/sorta-core/src/default_config.yaml
/tmp/sorta-preview --scan-why "$HOME/Downloads" <<'YAML'
top_rule_wins: true
ignore: ['secret*', '*.bak']
rules:
  - folder: Archives
    larger_than: 10 MB
    smaller_than: 2 GB
YAML
```

Le scan liste les fichiers ordinaires visibles du premier niveau, par nom. Il écarte les liens directs et les noms indiquant un téléchargement ou un verrou. Les répertoires parents du chemin peuvent contenir des liens. Les fichiers ne sont ni ouverts pour lire leur contenu ni déplacés. Le résultat représente un instantané non atomique.

Les seuils sont stricts et décimaux (1 KB vaut 1 000 octets). Une règle de taille exige un scan. Les exclusions globales `ignore` s’appliquent aussi aux noms fournis en argument. Les motifs sont sensibles à la casse et acceptent notamment `*`, `?` et les classes comme `[a-z]`.

## Charger plusieurs règles

Tester la configuration fournie par Sorta depuis ce dossier avec

```sh
/tmp/sorta-preview --config-stdin facture.PDF photo.jpg archive.tar.gz README \
  < ../crates/sorta-core/src/default_config.yaml
```

Pour garder les brouillons sur place avant de classer les autres documents, utiliser par exemple

```sh
/tmp/sorta-preview --config-stdin brouillon.pdf facture.csv lettre.pdf <<'YAML'
top_rule_wins: true
rules:
  - stay: true
    keywords: [brouillon]
  - folder: Documents
    keywords: [.pdf, .csv, facture]
YAML
```

La règle correspondante de priorité la plus élevée décide. À priorité égale, la première gagne. Par défaut, un seul mot-clé suffit (`match: any`). Avec `match: all`, chaque condition doit être satisfaite. Un point initial indique un suffixe, y compris composé. Les autres mots sont recherchés dans le nom entier, extension incluse. La recherche ignore la casse, avec des différences Unicode possibles par rapport à Rust, notamment pour les accents décomposés.

## Combiner les critères et les priorités

Chaque groupe de `all_of` doit correspondre. Dans un groupe, une seule alternative suffit. Les groupes s’ajoutent aux conditions de `keywords`. La priorité vaut 0 par défaut. Une valeur négative désactive la règle. Le champ `name` est accepté comme libellé et ne participe pas au tri.

```sh
/tmp/sorta-preview --why "Acme facture.pdf" "Acme brouillon facture.pdf" photo.jpg <<'YAML'
top_rule_wins: true
rules:
  - folder: Documents
    keywords: [.pdf, .docx]
  - name: Factures Acme
    priority: 5
    folder: Comptabilité
    all_of: [[.pdf, .docx], [facture, invoice], acme, '!brouillon']
YAML
```

Le premier fichier rejoint Comptabilité dans l’aperçu, le second reste affecté à Documents et la photo ne correspond à aucune règle.

## Identifier la règle retenue

L’option `--why` lit le YAML sur l’entrée standard et indique le numéro de la règle gagnante dans le fichier, à partir de 1. `NO MATCH` distingue une absence de correspondance d’un maintien explicite par `stay`.

```sh
/tmp/sorta-preview --why facture.pdf brouillon.pdf notes.txt <<'YAML'
top_rule_wins: true
rules:
  - folder: Documents
    match: all
    keywords: [.pdf, '!brouillon']
  - stay: true
    keywords: [brouillon]
YAML
```

```text
RULE 1: MOVE facture.pdf -> Documents/facture.pdf
RULE 2: KEEP brouillon.pdf
NO MATCH: KEEP notes.txt
```

Avec `match: any`, la négation est une alternative. Par exemple, `[.pdf, '!brouillon']` accepte aussi tout fichier sans « brouillon », quelle que soit son extension. Utiliser `all` pour exclure les brouillons des PDF. Entourer les négations, le joker `'*'` et les mots numériques comme `'2025'` de guillemets simples. Une dernière règle avec `catch_all: true` peut servir de destination par défaut.

Le prototype exige `top_rule_wins: true`, une liste non vide de règles avec `keywords`, `all_of` ou `catch_all: true`, et soit `stay: true`, soit un dossier simple. Il refuse le document entier avant toute décision si une règle est invalide ou non prise en charge. Le code de sortie 2 signale une configuration ou une invocation invalide. Limites du YAML UTF-8 de 256 Kio, 8 niveaux et 8 192 nœuds. Les alias, expressions régulières et suppressions sont exclus.

Le résultat ne vérifie ni collisions ni permissions. Ne pas l’interpréter comme un script. Le parcours récursif, les écritures, l’annulation et l’interface restent à développer.

## Limites de sécurité

Seule la CLI reçoit Env et Stdio pour lire les arguments et afficher les décisions. Env permet aussi de lire les variables d’environnement. La CLI et sorta_os reçoivent Fs. Cette capacité permet techniquement les écritures. Le scan se limite aux listes et métadonnées par conception, sans confinement imposé par le système. La CI compare les manifestes à une liste approuvée et vérifie que le compilateur refuse de fournir Net au point d’entrée. Cela ne prouve pas l’absence de toute télémétrie. Le compilateur et son runtime restent dans le périmètre de confiance. La préparation de la CI télécharge le compilateur et la dépendance YAML verrouillée. Le parseur et le moteur ne reçoivent aucune capacité système.

Le code Rust, ses scripts d’installation et le site historique restent dans le dépôt comme références. Ces contrôles concernent uniquement la version Blood.

## Conventions retenues

- [Blood](https://github.com/anomalyco/blood/blob/dev/docs/style.md) guide la visibilité explicite et les effets déclarés dans les signatures.
- [Bleed](https://github.com/anomalyco/bleed/blob/HEAD/workspace.blood) et [Napkin Canvas](https://github.com/rassul-red/napkin-canvas/blob/HEAD/workspace.blood) séparent les modules dans un workspace avec une version commune.
- [Transfuse](https://github.com/s-kris/transfuse/blob/HEAD/src/app_tests.blood) et [Blood Web](https://github.com/anomalyco/blood-web/blob/HEAD/examples/blood-lang/worker/worker_tests.blood) illustrent les tests locaux avec entrées synthétiques. Pour les futurs tests disque, utiliser des dossiers temporaires avec nettoyage différé.

Prochaine étape dans la [roadmap](../docs/blood-rewrite/ROADMAP.md) — étendre les conditions et comparer les décisions des deux moteurs sur les mêmes entrées avant toute écriture.

## Conventions pour les prochains modules

[Switchblade](https://github.com/anomalyco/switchblade/blob/63addd12b6861b5e75c6711b297fe5cae9e29952/docs/ARCHITECTURE.md) compose ses services au démarrage. Chaque fonction déclare uniquement les services qu’elle utilise. Pour Sorta, garder les règles et la planification pures, puis injecter le disque et l’horloge au moment de l’exécution. La CLI et la future interface partageront les mêmes décisions typées, comme la [bibliothèque et la CLI de Thorn](https://github.com/anomalyco/thorn/blob/HEAD/LIBRARY.md).

Les tests de [session CLI](sorta_cli/src/main_tests.blood) remplacent les arguments et les flux du terminal en mémoire. Chaque scénario démarre avec un état indépendant. Pour reproduire un échec, lancer `blood test -k "mixed batch"` depuis ce dossier. Conserver le test du binaire en CI pour vérifier aussi le branchement réel des services.

Pour Undo et Recover, reprendre les [simulations rejouables de Switchblade](https://github.com/anomalyco/switchblade/blob/63addd12b6861b5e75c6711b297fe5cae9e29952/docs/SIMULATION.md). Partir d’une arborescence fictive, enregistrer la suite des opérations et le point de panne, puis transformer chaque échec minimal en test de régression. Pour la future interface, prévoir un mode de démonstration sans fenêtre ni accès aux dossiers personnels.
