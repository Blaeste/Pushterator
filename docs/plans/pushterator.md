# Plan — Pushterator

## Objectif

Un testeur de **push_swap**, autonome, avec l'interface de 42pal : le logo 42PAL à moustache, les cartes, les couleurs, et « push_swap tester » dessous. `./pushterator ../push_swap` (ou sans chemin : il cherche le projet) teste le projet et montre tout en direct. Il parle aussi le contrat de libfterator (`--json` format 1, `--stream`), pour entrer ensuite dans le menu Testers de 42pal.

**Le plan est fini quand** un étudiant lance `./pushterator`, choisit son push_swap, voit en direct le projet, les erreurs, le tri, les benchmarks 100 et 500 avec leurs points, son checker bonus et les fuites, peut regarder un tri dans le visualiseur, et que 42pal le lance depuis son menu Testers.

## Décisions (2026-11-25)

- **Nom** : Pushterator (`~/Desktop/pushterator`, plus tard `Blaeste/Pushterator` ; rien de poussé ni de créé sur GitHub sans accord).
- **Standalone et branchable dans 42pal** : `--json FICHIER` (format 1 de libfterator : `conformity`, `tests`, `error`, `notes`, plus `bench`) et `--stream` (une ligne JSON par événement).
- **Technique** : Python 3.10, bibliothèque standard pour le cœur ; l'interface reprend textual et rich copiés de 42pal (`vendor/`), rien à installer.
- **Langues** : l'anglais sert de clé, `locales/fr.json` comme dans 42pal. La langue : `--lang`, sinon `PAL42_LANG`, sinon celle de `~/.42pal/settings.json`, sinon l'anglais.
- **Extras de la première version** : visualiseur animé, checker bonus, fuites avec valgrind, Makefile et norme.
- **Aucun texte de sujet de 42** dans le dépôt, et **aucune vraie solution de push_swap** : les faux programmes des tests sont des tris naïfs en Python.

## Ce qui est vérifié

| Étape | Contrôles |
|---|---|
| Projet | copie de travail (le projet n'est jamais modifié), `make`, `NAME = push_swap`, règles `all clean fclean re` (et `bonus`), `cc` et `-Wall -Wextra -Werror`, pas de relink, effets de `clean`/`fclean`/`re`, norminette si présente |
| Erreurs | `Error` sur la sortie d'erreur, sans rien sur la sortie, pour : un argument non numérique, un doublon, un dépassement d'`int` ; rien du tout sans argument |
| Déjà trié | aucune opération pour 1 nombre, une liste triée, `INT_MIN INT_MAX` |
| Petits cas | les 6 permutations de 3 (3 coups au plus), les 120 de 5 (12 au plus), des tailles 2 à 20 |
| Aléatoire | des listes aléatoires (graine `--seed`), triées par le checker interne |
| Benchmarks | 100 et 500 nombres, `--runs` fois : moyenne, pire cas, points du barème (100 : 700/900/1100/1300/1500 ; 500 : 5500/7000/8500/10000/11500) |
| Checker bonus | `OK`, `KO`, `Error` (instruction inconnue, arguments invalides), rien sans argument |
| Fuites | quelques cas sous valgrind (erreur, petit, 100), si valgrind est installé |
| Robustesse | crash (signal), timeout, sortie illisible (opération inconnue) |
| Cas indéfinis | `+5`, `-0` avec `0`, `""`, une seule chaîne `"3 2 1"` : montrés, non comptés |

## Étapes

Chaque étape en TDD, puis les tests utilisateur.

**Avancement (2026-11-25)** : les étapes 1 à 11 sont faites, en local (rien de créé ni de poussé sur GitHub). Essai réel sur le push_swap de l'utilisateur : 5/5 et 5/5, `gcc` au lieu de `cc`, une valeur non initialisée vue par valgrind. Reste l'étape 12 (42pal), après la création du dépôt.

1. **Squelette** : lanceur, paquet, `vendor/`, `--version`, tests. *Vérif* : `python3 -m unittest`.
2. **Le checker interne** : les 11 opérations, lire une sortie, dire si c'est trié. *Vérif* : tests.
3. **Lancer push_swap** : timeout, sortie, erreur, signal ; les cas d'erreur, déjà triés, petits, aléatoires. *Vérif* : tests avec de faux push_swap.
4. **Benchmarks et points**. *Vérif* : tests.
5. **Le projet** : copie, make, règles, flags, relink, clean/fclean/re, norminette, bonus. *Vérif* : tests avec un petit projet C factice.
6. **Le checker bonus**. 7. **Valgrind**. *Vérif* : tests.
8. **Le rapport** : texte, JSON format 1, `--stream`, codes de sortie. *Vérif* : tests.
9. **Le plein écran** : accueil (logo, choix du dossier vivant), run en direct (barre, histogramme des coups), résultats, raccourcis. *Vérif* : tests pilot.
10. **Le visualiseur** : les piles a et b qui bougent, vitesse, pause, pas à pas. *Vérif* : tests pilot.
11. **Français, README**. 12. **Dans 42pal** : l'entrée du registre, après le premier push.

## Risques

- **Le barème** peut changer avec le sujet : les seuils sont à un seul endroit.
- **Les terminaux étroits** pour le visualiseur : 500 barres ne tiennent pas, on regroupe.
- **macOS** : valgrind absent ; le reste marche.
