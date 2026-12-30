# Parité avec Sorta Rust 0.21.0

Le [prototype](README.md) décide à partir de noms fournis en argument ou des métadonnées d’un dossier. La référence est le [code Rust du fork](../crates/sorta-core/src/config.rs). Les [tests du binaire](../scripts/blood_preview.py) vérifient des résultats attendus, sans exécuter le moteur Rust en parallèle.

| Fonction de référence | État Blood | Couverture et limites |
|---|---|---|
| Configuration YAML par dossier | Partiel | Entrée standard, 256 Kio, ordre explicite obligatoire, sans découverte automatique ni sauvegarde |
| Configuration par défaut | Testé | Les six destinations du YAML livré par Rust |
| Extensions et mots-clés | Partiel | Suffixes composés et sous-chaînes, sans normalisation NFC |
| Logique de sélection | Testé | any, all, all_of, négation, joker, catch_all |
| Priorités | Testé | Maximum, égalité départagée par ordre source, négatif désactivé |
| Libellé | Partiel | name validé puis ignoré |
| Diagnostic | Partiel | --why indique le numéro gagnant, le maintien ou l’absence de correspondance |
| Destination et maintien | Partiel | folder simple et stay en aperçu uniquement |
| Regex, anciens formats | Absent | Les options inconnues invalident la configuration |
| Taille | Testé | larger_than et smaller_than sur fichiers ordinaires |
| Exclusions | Partiel | ignore sur noms simples, téléchargements et verrous par nom |
| Scan | Partiel | Un niveau, sans liens directs ni fichiers cachés |
| Dates, source, tags, contenu, OCR | Absent | Aucun filtre associé |
| Dossiers, doublons, fichiers liés | Absent | Aucune analyse de groupe |
| Renommage, copie, déplacement, corbeille, compression, conversion | Absent | Aucune mutation |
| Collisions, journal, annulation et reprise | Absent | Aucun plan exécutable |
| Surveillance et automatisation | Absent | Aucune tâche de fond |
| JSON agents, langage naturel, traductions, Raycast, interface graphique | Absent | CLI de prévisualisation uniquement |
| Mise à jour intégrée | Exclue | Choix du fork hors ligne |

Le parseur reconnaît 10 des 37 champs de règle Rust à des degrés différents (`name`, `folder`, `stay`, `keywords`, `match`, `all_of`, `priority`, `catch_all`, `larger_than`, `smaller_than`). Ce nombre mesure le vocabulaire accepté, pas la progression globale.
