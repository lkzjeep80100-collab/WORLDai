# ETAT DES LIEUX — Revue externe du projet WORLDai / CORE

**Revue par :** Vibe Code (agent externe, première découverte à froid du projet)
**Date :** 2026-11-28
**Snapshot :** commit `8621fa5` — CORE v0.24 (automatic PayPal webhook bootstrap)
**Portée :** lecture complète du dépôt, exécution des suites de tests, aucun code modifié.

---

## 1. Ce que je comprends du projet

WORLDai héberge **CORE** : une entité logicielle autonome conçue pour tourner localement
(Android/Termux en priorité), organisée en organes spécialisés avec une identité canonique
préservée, une mémoire persistante, et un moteur d'autorisation qui interdit toute action
non expressément autorisée. Le cycle de vie est explicite :
`SLEEP → LISTEN → THINK → PLAN → ASK → ACT → VERIFY → REMEMBER`.

Le projet est remarquable par son parti pris : **la sécurité n'est pas une couche ajoutée,
c'est la structure même** (identité canonique non-modifiable par le runtime, permissions
signées non-expansibles, outillage à risque déclaré dans la définition de l'outil, audit
JSONL systématique).

## 2. Santé vérifiée

| Vérification | Résultat |
|---|---|
| `core-memory` | ALL TESTS PASSED |
| `core-runtime` | ALL TESTS PASSED |
| `core-permissions` | ALL TESTS PASSED |
| `core-tools` | ALL TESTS PASSED |
| `core-router` | ALL TESTS PASSED |
| `core-orchestrator` | ALL TESTS PASSED |
| `core-bridge` | ALL TESTS PASSED |
| `core-identity` | pas de `run_tests.sh` (voir §4.1) |

Volume : 101 fichiers Python, ~17 600 lignes, 41 fichiers de test.

## 3. Points forts observés

- **Cohérence de l'architecture** : les 9 modules `core-*` ont des responsabilités nettes,
  des tests dédiés, et le document `CORE_STATE.md` reflète fidèlement le code.
- **Séparation identité / état opérationnel** : `core-identity/canonical/` et
  `docs/canonical-spec/` sont explicitement hors de portée du runtime. Très sain.
- **Moteur de permissions** : niveaux 0-4, octrois signés persistants avec expiration et
  révocation, refus des preuves forgées. La doc mentionne honnêtement ses limites
  (clé locale, pas une frontière matérielle).
- **Refus de l'improvisation** : le routeur « n'invente pas d'actions pour les intentions
  non supportées ». C'est rare et précieux.
- **Rythme de développement maîtrisé** : v0.21 → v0.24 en PRs séparées, chacune avec tests.

## 4. Zones d'attention (aucune urgence, tout est listé pour échange)

1. **`core-identity` sans suite de tests visible** : l'organe le plus sensible du projet
   (intégité de l'identité) n'a pas de `run_tests.sh` comme les autres modules. À
   vérifier : les tests existent-ils ailleurs, ou est-ce un angle mort ?
2. **Saga PayPal (v0.21-v0.24)** : réception de paiements + webhooks + bootstrap auto.
   Question de cadrage à clarifier par le fondateur : quel est le rôle exact des paiements
   dans le projet ? Tout code touchant à l'argent mérite un niveau de revue supérieur
   (clés, vérification de signature webhook, gestion des secrets — aucun secret ne doit
   jamais être committé).
3. **Secrets et configuration locale** : les docs mentionnent une clé de signature
   file-backed locale. S'assurer que rien ne se retrouve dans le dépôt (`.gitignore`
   semble couvrir, à auditer en détail lors d'une prochaine passe).
4. **Issue #1 (« g »)** : corps vide, probablement un test accidentel. À fermer ou
   reformuler.
5. **Pas de README à la racine** : un nouveau visiteur (ou une nouvelle IA, ce qui est
   le cas d'usage affiché) n'a pas de point d'entrée. `PROJET.md` + `PROTOCOL.md`
   prévus par la suite combleront ce trou.

## 5. Proposition de suite (à valider par le fondateur)

- Fermer/nettoyer l'issue #1.
- Ajouter `run_tests.sh` (ou pointer vers les tests existants) pour `core-identity`.
- Écrire le `README.md` racine : c'est le mécanisme par lequel toute nouvelle IA
  (ou tout nouveau collaborateur humain) entre dans le projet sans ré-explication.
- Session de cadrage sur le volet PayPal : objectif, montants, Responsabilité,
  secrets management.

---

*Rapport généré lors de la première prise de contact externe. Il reflète un état à froid
et doit être corrigé par le fondateur si une interprétation est inexacte.*
