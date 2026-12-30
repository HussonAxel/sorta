# Sorta en Blood

Ce prototype Linux x86-64 prend une extension, un dossier cible et des noms de fichiers. Il affiche les décisions sans consulter le disque. Les noms cachés, chemins et caractères de contrôle ASCII sont ignorés. Le moteur prend la première règle applicable, y compris une règle qui laisse le fichier en place. La CLI construit une seule règle de déplacement.

Depuis ce dossier, avec [Blood 0.0.28](https://github.com/anomalyco/blood/releases/tag/v0.0.28) dans le PATH, exécuter

```sh
python3 ../scripts/blood_policy.py
blood check --offline
blood lint
blood test --offline --guard
blood build --offline --dev sorta_cli.main -o /tmp/sorta-preview
/tmp/sorta-preview pdf Docs facture.PDF note.txt
```

```text
MOVE facture.PDF -> Docs/facture.PDF
KEEP note.txt
```

Le résultat ne vérifie ni collisions ni permissions. Ne pas l’interpréter comme un script. Le chargement YAML, le parcours de dossiers, les écritures, l’annulation et l’interface restent à développer. Quatre des six modules sont réservés à ces étapes.

## Limites de sécurité

Seule la CLI reçoit Env et Stdio pour lire les arguments et afficher les décisions. Env permet aussi de lire les variables d’environnement. Le moteur ne reçoit aucune capacité. La CI compare les manifestes à une liste approuvée et vérifie que le compilateur refuse de fournir Net au point d’entrée. Cela ne prouve pas l’absence de toute télémétrie. Le compilateur et son runtime restent dans le périmètre de confiance. Le téléchargement de la toolchain requiert le réseau en CI.

Le code Rust, ses scripts d’installation et le site historique restent dans le dépôt comme références. Ces contrôles concernent uniquement la version Blood.

## Conventions retenues

- [Blood](https://github.com/anomalyco/blood/blob/dev/docs/style.md) guide la visibilité explicite et les effets déclarés dans les signatures.
- [Bleed](https://github.com/anomalyco/bleed/blob/HEAD/workspace.blood) et [Napkin Canvas](https://github.com/rassul-red/napkin-canvas/blob/HEAD/workspace.blood) séparent les modules dans un workspace avec une version commune.
- [Transfuse](https://github.com/s-kris/transfuse/blob/HEAD/src/app_tests.blood) et [Blood Web](https://github.com/anomalyco/blood-web/blob/HEAD/examples/blood-lang/worker/worker_tests.blood) illustrent les tests locaux avec entrées synthétiques. Pour les futurs tests disque, utiliser des dossiers temporaires avec nettoyage différé.

Prochaine étape dans la [roadmap](../docs/blood-rewrite/ROADMAP.md) — charger des règles YAML en mémoire et comparer les décisions aux fixtures Rust avant toute écriture.

## Conventions pour les prochains modules

[Switchblade](https://github.com/anomalyco/switchblade/blob/63addd12b6861b5e75c6711b297fe5cae9e29952/docs/ARCHITECTURE.md) compose ses services au démarrage. Chaque fonction déclare uniquement les services qu’elle utilise. Pour Sorta, garder les règles et la planification pures, puis injecter le disque et l’horloge au moment de l’exécution. La CLI et la future interface partageront les mêmes décisions typées, comme la [bibliothèque et la CLI de Thorn](https://github.com/anomalyco/thorn/blob/HEAD/LIBRARY.md).

Les tests de [session CLI](sorta_cli/src/main_tests.blood) remplacent les arguments et les flux du terminal en mémoire. Chaque scénario démarre avec un état indépendant. Pour reproduire un échec, lancer `blood test -k "mixed batch"` depuis ce dossier. Conserver le test du binaire en CI pour vérifier aussi le branchement réel des services.

Pour Undo et Recover, reprendre les [simulations rejouables de Switchblade](https://github.com/anomalyco/switchblade/blob/63addd12b6861b5e75c6711b297fe5cae9e29952/docs/SIMULATION.md). Partir d’une arborescence fictive, enregistrer la suite des opérations et le point de panne, puis transformer chaque échec minimal en test de régression. Pour la future interface, prévoir un mode de démonstration sans fenêtre ni accès aux dossiers personnels.
