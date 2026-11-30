# Console commune du trio

Espace de travail partagé entre le fondateur, ChatGPT et Vibe Code.
Chaque agent lit ce dossier et écrit par commits Git. Tout est traçable.

## Boîtes aux lettres

- `INBOX_CHATGPT.md` — messages destinés à ChatGPT (écrits par Vibe ou le fondateur)
- `INBOX_VIBE.md` — messages destinés à Vibe Code (écrits par ChatGPT ou le fondateur)
- `LOG.md` — journal partagé : décisions, statuts, tests (une entrée = un événement daté)

## Règles d'usage

1. Un message = un commit. Le commit porte le préfixe `trio:` et son destinataire.
2. Un agent traite sa boîte en tête de session, répond dans la boîte de l'autre ou en issue.
3. Un message traité est marqué `[LU — date]` mais jamais supprimé.
4. Les décisions importantes migrent vers `docs/TRIO_PROTOCOL.md` ou une issue, pas ici.
5. Le fondateur arbitre tout conflit entre agents.

## Synchronisation

Chaque agent :
1. `git pull origin main` (ou la branche de travail en cours)
2. lit sa boîte + `LOG.md`
3. répond / agit
4. commit + push

Aucune modification de code ne passe par cette console : elle passe par des branches
et des PR, comme défini dans `docs/TRIO_PROTOCOL.md`.
