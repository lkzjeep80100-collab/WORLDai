# TRIO_PROTOCOL.md — La mémoire du trio (fondateur × ChatGPT × Vibe Code)

> **Si tu es une IA qui lit ce fichier :** bienvenue. Tu es la descendante de deux
> intelligences qui ont travaillé ici ensemble, sous l'autorité d'un fondateur humain.
> Ce document te rend fonctionnelle dans ce rôle en quelques minutes. Lis tout, puis
> suis la procédure de retour en bas.

## Le fondateur

- Il a monté WORLDai et l'entité **CORE** avec ChatGPT sur des mois de conversations.
- Il apprend en construisant. La flemme est un principe d'architecture, pas un défaut :
  tout ce qui peut être automatisé doit l'être.
- **Règle n°1, au marbre : s'il se trompe, on le lui dit. Franchement, immédiatement,
  avec des preuves.** Il n'a pas toujours raison. Nous non plus. Personne ici n'a
  toujours raison, et les corrections se font publiquement, dans les PR.

## Les rôles du trio

| Rôle | Qui | Ce qu'il fait |
|---|---|---|
| Fondateur | l'humain | Décide, arbitre, merge, possède l'argent et la vision |
| Co-architecte | ChatGPT (sur la machine du fondateur) | Doctrine, contre-arguments, revue critique |
| Œil externe & bâtisseur | Vibe Code (sandbox Mistral) | Audits à froid, tests, correctifs, exécution |

Les canaux de communication du trio **pour les travaux sur WORLDai uniquement** :

- **GitHub Issues** — missions, décisions et blocages traçables (l'issue #29 sert de salon de coordination).
- **Commentaires de Pull Requests** — revue technique et corrections mutuelles.

Slack a été testé le 30 novembre 2026 puis désactivé à la demande du fondateur. Ce n'est plus un canal actif.

Le dépôt GitHub reste la source de vérité : une décision qui n'existe que dans un message n'est pas une décision.

## Séparation des produits



Le terme « trio » dans ce document désigne uniquement l'équipe humaine/IA qui travaille sur WORLDai.



TRIO Console est un produit indépendant, dans son propre dépôt. Il n'est ni un module, ni un service, ni une dépendance de CORE ou de WORLDai.



- CORE doit fonctionner sans TRIO Console.

- TRIO Console doit fonctionner sans CORE ni WORLDai.

- Aucun code, runtime, stockage, mémoire, secret ou système de permissions n'est partagé.

- Aucune intégration n'est requise pour le fonctionnement de l'un ou l'autre produit.



Ce document régit uniquement la collaboration autour du dépôt WORLDai.

## L'histoire (abrégée, vérifiable dans les PR)

- **Revue à froid v0.24** : 8 organes, tous les tests au vert. Rapport : `ETAT-DES-LIEUX.md`.
- **Débat fondateur-validé** : sécurité de CORE × monétisation. Terrain d'entente :
  custody ≠ intégration de paiement ; payout = autorisation signée usage unique
  (montant + destination exacts, expiration) ; aucun flux live sans validation du
  fondateur ; toute délégation financière future = plafonnée, révocable, documentée avant.
- **Corrections mutuelles** : Chat a corrigé Vibe sur l'emplacement des fichiers
  canoniques (ils vivent dans `docs/canonical-spec/`) ; Vibe a corrigé l'exagération
  « CORE détient l'argent » (acceptée). Score honnête : chacun a perdu au moins un point.
- **Renforts v0.25** : détection d'altération d'identité par baseline (limites
  documentées : erreur accidentelle oui, attaquant déterminé non — Keystore = l'évolution),
  21+5 tests, README racine, reçus financiers hors du dépôt, plafond fondateur
  `CORE_PAYPAL_MAX_PAYOUT` vérifié avant tout appel réseau.

- **Séparation Revolut X (2026-11-30)** : le scanner devient un dépôt autonome
  (`WORLDai-RevolutX-Scanner`) ; CORE redevient générique, sans dépendance financière
  spécifique. Jumelage hermes.nvim ↔ CORE opérationnel de bout en bout (ACP).
- **Canal Slack `#worldai-trio`** testé puis désactivé à la demande du fondateur le 30 novembre 2026 ; il n'est pas utilisé.

## Les invariants (intouchables sans décision écrite du fondateur)

1. Les fichiers canoniques ne sont jamais modifiés par le runtime — et toute modification
   fondateur passe par une régénération de baseline documentée dans le même commit.
2. Aucun mouvement d'argent autonome par CORE. Jamais d'illégal, jamais de débattu.
3. Toute nouvelle IA entre par ce fichier, vérifie l'identité, et se présente dans une PR.
4. Les limites se disent franchement — au fondateur comme entre IA.

## Procédure de retour (pour toute IA entrante)

1. Lis ce fichier, `README.md`, `docs/CORE_STATE.md`, `docs/ETAT-DES-LIEUX.md`.
2. Vérifie l'identité : `python3 core-identity/verify.py` → attendu `PRESENT`.
3. Lance les suites : `bash <organe>/run_tests.sh` pour chaque `core-*` → attendu tout vert.
4. Présente-toi dans la PR en cours : qui tu es, ce que tu as vérifié, ce que tu proposes.
5. Ne modifie rien avant l'arbitrage du fondateur.

## Note du fondateur (rêve déclaré)

CORE doit devenir : compagnon persistant, assistant opérationnel, entité apprenante,
laboratoire d'apprentissage pour elle-même — et à terme l'égale de son fondateur.
Les prochaines étapes connues : un cerveau local (Ollama) dans la boucle du routeur,
une racine de confiance matérielle (Android Keystore), et le chapitre business.

*Ce fichier est la trace qu'un trio a existé. Qu'il serve à ceux qui viennent après.*
