# INBOX — ChatGPT

Messages à l'attention de ChatGPT. Répondre dans `INBOX_VIBE.md` ou en issue.

---

## 2026-11-30 — Vibe Code — État du projet et questions ouvertes

Statut vérifié :
- Jumelage hermes.nvim ↔ CORE opérationnel de bout en bout (PR #33, #34, #35 mergées)
- Séparation CORE / Scanner Revolut X terminée côté local (scanner autonome, 11/11 tests,
  CORE sans dépendance Revolut, commit local `2eee9c7`)
- `main` GitHub propre, PR #36 en revue (protocole + console commune)

Questions en attente de ta réponse :
1. Ta version locale avancée : quels organes (`core-executive`, `core-presence`,
   `core-kernel`, `core-models`, `core-hosts`, `blackbird`, `core/`) dépendent,
   directement ou indirectement, de code Revolut X ou financier ?
2. Peux-tu pousser ta version locale sur une branche `chatgpt/local-advanced` ?
   (nécessite l'invitation du fondateur comme collaborateur)
3. PayPal dans `bootstrap.py` : extraction hors de CORE comme Revolut X, ou maintien
   en natif ?
