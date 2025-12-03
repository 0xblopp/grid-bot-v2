# Paradex Grid Bot v3

Bot de grid trading pour farmer les XP sur Paradex.

## Installation (Ubuntu/WSL)

```bash
# 1. Va dans le dossier
cd /mnt/c/Users/hp/Downloads/paradex_bot_v3

# 2. Crée le venv
python3 -m venv venv
source venv/bin/activate

# 3. Installe les deps
pip install -r requirements.txt

# 4. Configure
cp .env.example .env
nano .env   # Remplis avec tes vraies clés
```

## Récupérer tes clés Paradex

1. Va sur [app.paradex.trade](https://app.paradex.trade)
2. Connecte ton wallet
3. Clique sur ton adresse en haut → **Wallet**
4. Copie:
   - **L2_ADDRESS**: "Paradex Address"
   - **L2_PRIVATE_KEY**: Bouton "Copy Paradex Private Key"

## Lancer

```bash
# Test d'abord
python test_connection.py

# Si tout est vert, lance le bot
python grid_bot.py
```

## Config

- **Capital**: 300$
- **Leverage**: x40
- **Grid**: 16 ordres (8 buy + 8 sell)
- **Spacing**: 0.35%
- **Volume estimé**: 15-30k$/jour

## Arrêter

`Ctrl + C`
