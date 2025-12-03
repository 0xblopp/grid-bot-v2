Voici un fichier **README.md** complet et professionnel pour ton nouveau repository. Il documente les deux stratégies (les deux scripts), l'installation, la configuration et les risques.

Tu peux copier ce contenu directement dans un fichier nommé `README.md` à la racine de ton dossier.

-----

# 🚀 Paradex Multi-Strategy Trading Bot

Ce projet contient deux bots de trading automatisés pour [Paradex](https://paradex.trade), conçus pour tourner en **Mainnet** avec du capital réel.

Il combine deux stratégies puissantes (Grid Trading & EMA Cross) fonctionnant en parallèle avec une interface terminal (TUI) avancée pour un monitoring en temps réel.

## 📋 Fonctionnalités

  * **⚡ Double Stratégie Simultanée :** Exécute un Grid Bot sur une paire et un Sniper EMA sur une autre.
  * **🔄 Active Grid & Replenish :** Le Grid Bot replace automatiquement les ordres exécutés (Take Profit) pour créer un cycle de profit infini.
  * **📈 Martingale Intelligente :** Augmentation de la taille des positions (x1.2) à chaque niveau pour moyenner le prix d'entrée agressivement.
  * **🖥️ Dashboard V15 (Rich UI) :** Interface terminal fluide (anti-flicker) affichant le PnL, l'Equity, les ordres actifs, les logs système et l'historique des trades.
  * **🛡️ Gestion des Risques :** Rebalancing automatique si le prix sort de la grille (+/- 4%) et gestion stricte des leviers.

## 🛠️ Les Deux Bots Disponibles

Le projet contient deux scripts principaux, selon la paire que vous souhaitez trader avec le Grid :

### 1\. `real_bot_grid_sol.py` (Stratégie A)

  * **GRID sur SOL-USD-PERP :**
      * Marge de base : $50 (x30 Levier = $1500 position initiale).
      * 10 Niveaux, Espacement 0.10%.
  * **EMA Cross sur BTC-USD-PERP :**
      * Mode "Sniper" (Marge $500, x20 Levier).
      * Take Profit +10% / Stop Loss -5%.

### 2\. `real_bot_grid_btc.py` (Stratégie B)

  * **GRID sur BTC-USD-PERP :**
      * Même configuration Grid (Marge $50, x30, Martingale).
  * **EMA Cross sur SOL-USD-PERP :**
      * Même configuration Sniper.

## ⚙️ Installation

### 1\. Cloner le repository

```bash
git clone https://github.com/VOTRE_NOM/paradex-grid-bot.git
cd paradex-grid-bot
```

### 2\. Créer un environnement virtuel

```bash
python -m venv venv
# Windows :
.\venv\Scripts\Activate.ps1
# Mac/Linux :
source venv/bin/activate
```

### 3\. Installer les dépendances

```bash
pip install -r requirements.txt
```

*Le fichier `requirements.txt` doit contenir : `paradex-py`, `pandas`, `pandas_ta`, `rich`, `python-dotenv`.*

### 4\. Configuration (.env)

Créez un fichier `.env` à la racine et ajoutez vos clés API Mainnet :

```env
ENVIRONMENT=PROD
L2_ADDRESS=0x_VOTRE_ADRESSE_PARADEX
L2_PRIVATE_KEY=0x_VOTRE_CLE_PRIVEE_PARADEX
```

> **⚠️ Important :** Ne partagez jamais ce fichier. Assurez-vous qu'il est bien dans votre `.gitignore`.

## 🚀 Utilisation

Lancez simplement le script correspondant à la stratégie de votre choix :

**Pour lancer le Grid sur SOL :**

```bash
python real_bot_grid_sol.py
```

**Pour lancer le Grid sur BTC :**

```bash
python real_bot_grid_btc.py
```

## 📊 Interface (Dashboard)

Le terminal affichera :

1.  **En-tête :** Votre Equity (Valeur totale), Balance (Cash dispo), PnL Total et Volume généré.
2.  **Panneau Gauche :** État des deux stratégies (Prix, Volume, Position nette).
3.  **Panneau Droite :** Carnet d'ordres actifs du Grid Bot.
4.  **Bas :** Logs système en temps réel et Historique des derniers trades (avec PnL réalisé).

## ⚠️ Avertissement (Disclaimer)

**Ce logiciel est fourni à des fins éducatives uniquement.**

  * Le trading de crypto-monnaies avec effet de levier comporte un **risque élevé de perte en capital**.
  * Les stratégies "Martingale" peuvent liquider un compte rapidement en cas de fort mouvement directionnel sans correction.
  * L'auteur n'est pas responsable des pertes financières directes ou indirectes causées par l'utilisation de ce bot.
  * **Testez toujours** avec des montants minimes avant d'engager un capital important.

-----

*Made for the Paradex Community*
